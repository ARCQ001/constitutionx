"""Loading the whole-Constitution extraction as drafts (migration 0013, ADR 0019).

Same discipline as the Part III loader (``scripts.part_iii.load``): **plan** with reads only,
then **apply** with inserts only.

- The approved ``content_source`` row must already exist and match (``find_source``); this
  command never creates or changes it.
- Each structural unit (Preamble, Part, Chapter, sub-heading, Schedule, Schedule part,
  Appendix) is found by its stable ``key``. Absent: inserted at ``draft`` with its parent.
  Present and identical: left alone. Present and different, whatever its status: a
  **conflict**, and nothing at all is loaded.
- Each Article is found by ``(number, source)``. Absent: inserted at ``draft`` with its
  ``article_source_detail``. Present with the same text and title: left alone, and only a
  missing detail row is inserted (no stored Article row is ever updated, so ids, bookmarks and
  progress stay exactly as they are). Present and different: a conflict.
- A stored ``article_source_detail`` that differs from the extraction (its notes, pages,
  titles or layout) is reported. For an Article still in ``draft`` it is refreshed only with
  ``--refresh-draft-details``; for any other status it is a conflict. Without the flag the
  load stops, so a stored detail never silently differs from the extraction.
- A stored unit that differs from the extraction is replaced only with
  ``--supersede-changed-drafts``, and only while it is a ``draft`` with no child unit and no
  Article under it: a new draft row is inserted that ``supersedes`` it, and the old row is
  marked superseded (it was never served, so nothing points at it). Any other changed unit stays
  a conflict.

A second run changes nothing. Nothing is marked verified, except by ``--test-fixture-review``,
which only a database whose name ends in ``_test`` accepts: it marks the drafts *this run
inserted* verified by a clearly named synthetic fixture user and records each as a
``content_review`` whose note says it is a test fixture, not a review. Demo and production
databases refuse it, so their review gates stay real.

    python -m scripts.constitution.load --dry-run
    python -m scripts.constitution.load
    python -m scripts.constitution.load --expect-no-changes
    python -m scripts.constitution.load --refresh-draft-details   # drafts' details only
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import ArticleSourceDetail, ConstitutionNode
from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, VerificationStatus
from app.db.models.identity import User
from app.schemas.jsonb.constitution import (
    LAYOUT_APPROVAL_MARK,
    LayoutIndents,
    SourceNotes,
    SourcePages,
    Structure,
    structure_sha256,
)
from scripts.constitution.extract import EXTRACTOR_VERSION, MANIFEST_KEY
from scripts.constitution.extract import OUTPUT_NAME as TEXT_NAME
from scripts.constitution.inventory import OUTPUT_NAME as INVENTORY_NAME
from scripts.part_iii.db import database_url, session_scope
from scripts.part_iii.load import find_source, source_conflicts
from scripts.part_iii.source import EXPECTED_SHA256, MANIFEST_NAME, PROCESSED_DIR

FIXTURE_EMAIL = "test-fixture-reviewer@constitutionx.invalid"
UNUSABLE_HASH = (
    "!"  # matches no password hash format: the fixture account can never sign in  # noqa: S105
)
FIXTURE_NOTE = (
    "TEST FIXTURE: marked verified automatically so the isolated integration environment can "
    "serve the whole corpus. This is not a content review and not the owner's approval."
)


class LoadError(Exception):
    """The load would conflict with what is stored, or the artifacts do not check."""


# --- artifacts ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Corpus:
    records: list[dict[str, Any]]
    inventory: dict[str, Any]

    @property
    def nodes(self) -> list[dict[str, Any]]:
        return [r for r in self.records if r["kind"] != "article"]

    @property
    def articles(self) -> list[dict[str, Any]]:
        return [r for r in self.records if r["kind"] == "article"]


def read_corpus(directory: Path = PROCESSED_DIR) -> Corpus:
    """The committed extraction and inventory, checked against the manifest."""
    manifest = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))
    data = (directory / TEXT_NAME).read_bytes()
    entry = manifest.get(MANIFEST_KEY) or {}
    if entry.get("sha256") != hashlib.sha256(data).hexdigest():
        raise LoadError(f"{TEXT_NAME} does not match its manifest checksum")
    if entry.get("source", {}).get("sha256") != EXPECTED_SHA256:
        raise LoadError("the extraction is not of the approved PDF")
    records = [json.loads(line) for line in data.decode("utf-8").splitlines()]
    for record in records:
        text = record["official_text"].encode("utf-8")
        if hashlib.sha256(text).hexdigest() != record["text_sha256"]:
            raise LoadError(f"{record['key']}: text_sha256 does not match its text")
    inventory = json.loads((directory / INVENTORY_NAME).read_text(encoding="utf-8"))
    return Corpus(records, inventory)


# --- hierarchy -----------------------------------------------------------------------------


def hierarchy(inventory: Mapping[str, Any]) -> tuple[dict[str, str | None], dict[str, int]]:
    """Each key's parent key (innermost containing unit) and its printed order."""
    parent: dict[str, str | None] = {}
    order: dict[str, int] = {}
    part = chapter = subheading = schedule = None
    for entry in inventory["entries"]:
        key, kind = entry["key"], entry["kind"]
        order[key] = int(entry["order"])
        if kind == "preamble":
            parent[key] = None
        elif kind == "part":
            parent[key], part, chapter, subheading = None, key, None, None
        elif kind == "chapter":
            parent[key], chapter, subheading = part, key, None
        elif kind == "subheading":
            parent[key] = chapter or part
            subheading = key
        elif kind == "article":
            parent[key] = subheading or chapter or part
        elif kind == "schedule":
            parent[key], schedule, part, chapter, subheading = None, key, None, None, None
        elif kind == "schedule_part":
            parent[key] = schedule
        elif kind == "appendix":
            parent[key], schedule = None, None
    return parent, order


# --- plan ----------------------------------------------------------------------------------


@dataclass
class LoadPlan:
    source_id: uuid.UUID | None
    source_problems: list[str]
    node_inserts: list[str] = field(default_factory=list)
    node_supersedes: list[str] = field(default_factory=list)  # changed drafts, by request
    node_unchanged: list[str] = field(default_factory=list)
    article_inserts: list[str] = field(default_factory=list)
    article_unchanged: list[str] = field(default_factory=list)
    detail_inserts: list[str] = field(default_factory=list)
    detail_refreshes: list[str] = field(default_factory=list)  # draft Articles only
    conflicts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.source_id is not None and not self.source_problems and not self.conflicts

    @property
    def changes(self) -> bool:
        return bool(
            self.node_inserts or self.node_supersedes or self.article_inserts
            or self.detail_inserts
            or self.detail_refreshes
        )  # fmt: skip

    def report(self) -> str:
        return (
            f"source: {'present' if self.source_id else 'MISSING (load Part III first)'}\n"
            f"units: insert {len(self.node_inserts)}, supersede (changed drafts) "
            f"{len(self.node_supersedes)} {self.node_supersedes[:20]}, "
            f"unchanged {len(self.node_unchanged)}\n"
            f"articles: insert {len(self.article_inserts)} as draft, "
            f"unchanged {len(self.article_unchanged)}\n"
            f"source details: insert {len(self.detail_inserts)}, differ from the extraction "
            f"(draft Articles) {len(self.detail_refreshes)} {self.detail_refreshes[:20]}\n"
            f"conflicts (never overwritten): {len(self.conflicts)} {self.conflicts[:20]}\n"
            + "".join(f"source problem: {p}\n" for p in self.source_problems)
        )


async def _has_dependants(session: AsyncSession, node_id: uuid.UUID) -> bool:
    """A current child unit or an Article placed under the unit."""
    child = await session.scalar(
        select(ConstitutionNode.id).where(
            ConstitutionNode.parent_id == node_id, ConstitutionNode.superseded_by_id.is_(None)
        )
    )
    article = await session.scalar(
        select(ArticleSourceDetail.id).where(ArticleSourceDetail.node_id == node_id)
    )
    return child is not None or article is not None


def _node_matches(row: ConstitutionNode, record: Mapping[str, Any], order: int) -> bool:
    return (
        row.text_sha256 == record["text_sha256"]
        and row.title == record["title"]
        and row.legal_status == record["legal_status"]
        and row.order_index == order
        and _structure_dump(row.structure) == record["structure"]
    )


def _structure_dump(structure: Structure | None) -> dict[str, Any] | None:
    return None if structure is None else structure.model_dump()


async def plan_load(
    session: AsyncSession, corpus: Corpus, *, supersede_drafts: bool = False
) -> LoadPlan:
    source = await find_source(session)
    if source is None:
        return LoadPlan(None, ["the approved content_source row is not present"])
    plan = LoadPlan(source.id, source_conflicts(source))
    _, order = hierarchy(corpus.inventory)
    nodes = {
        row.key: row
        for row in (
            await session.execute(
                select(ConstitutionNode).where(
                    ConstitutionNode.source_id == source.id,
                    ConstitutionNode.superseded_by_id.is_(None),
                )
            )
        ).scalars()
    }
    for record in corpus.nodes:
        node = nodes.get(record["key"])
        if node is None:
            plan.node_inserts.append(record["key"])
        elif _node_matches(node, record, order[record["key"]]):
            plan.node_unchanged.append(record["key"])
        elif (
            supersede_drafts
            and node.verification_status is VerificationStatus.DRAFT
            and not await _has_dependants(session, node.id)
        ):
            plan.node_supersedes.append(record["key"])
        else:
            plan.conflicts.append(f"{record['key']} ({node.verification_status.value})")
    articles = {
        row.number: row
        for row in (
            await session.execute(select(Article).where(Article.source_id == source.id))
        ).scalars()
    }
    details = {
        d.article_id: d for d in (await session.execute(select(ArticleSourceDetail))).scalars()
    }
    for record in corpus.articles:
        _plan_article(plan, articles.get(record["number"]), record, details)
    return plan


def _dump(model: Any) -> Any:
    return None if model is None else model.model_dump(mode="json")


def _detail_matches(detail: ArticleSourceDetail, record: Mapping[str, Any]) -> bool:
    return bool(
        detail.contents_title == record["contents_title"]
        and detail.body_title == record["body_title"]
        and detail.legal_status == record["legal_status"]
        and detail.layout == record["layout"]
        and detail.text_sha256 == record["text_sha256"]
        and _dump(detail.indents) == _dump(_indents(record))
        and _structure_dump(detail.structure) == record["structure"]
        and _dump(detail.source_pages) == _dump(_pages(record))
        and _dump(detail.notes) == _dump(_notes(record))
    )


def _plan_article(
    plan: LoadPlan,
    row: Article | None,
    record: Mapping[str, Any],
    details: Mapping[uuid.UUID, ArticleSourceDetail],
) -> None:
    number = record["number"]
    if row is None:
        plan.article_inserts.append(number)
        plan.detail_inserts.append(number)
        return
    if row.official_text == (record["official_text"] or None) and row.title == record["title"]:
        plan.article_unchanged.append(number)
    else:
        plan.conflicts.append(f"article {number} ({row.verification_status.value})")
        return
    detail = details.get(row.id)
    if detail is None:
        plan.detail_inserts.append(number)
    elif not _detail_matches(detail, record):
        if row.verification_status is VerificationStatus.DRAFT:
            plan.detail_refreshes.append(number)
        else:
            plan.conflicts.append(f"article {number} detail ({row.verification_status.value})")


# --- apply ---------------------------------------------------------------------------------


def _pages(record: Mapping[str, Any]) -> SourcePages:
    pages = record["source_pages"]
    return SourcePages(pdf=list(pages["pdf"]), printed_on_page=dict(pages["printed_on_page"]))


def _notes(record: Mapping[str, Any]) -> SourceNotes:
    return SourceNotes.model_validate(
        {
            "omitted_headings": record["omitted_headings"],
            "unanchored_notes": record["unanchored_notes"],
            "orphan_markers": [
                {"pdf_page": page, "label": label} for page, label in record["orphan_markers"]
            ],
            "omission_evidence": record.get("omission_evidence"),
            "visual_check": record["visual_check"],
            "source_gaps": record["source_gaps"],
        }
    )


def _structure(record: Mapping[str, Any]) -> Structure | None:
    return None if record["structure"] is None else Structure.model_validate(record["structure"])


def _indents(record: Mapping[str, Any]) -> LayoutIndents | None:
    return None if record["indents"] is None else LayoutIndents(levels=list(record["indents"]))


async def apply_load(
    session: AsyncSession, corpus: Corpus, plan: LoadPlan
) -> dict[str, list[uuid.UUID]]:
    """Carry out ``plan`` in the caller's transaction; the ids inserted, by table."""
    if not plan.ok or plan.source_id is None:
        raise LoadError(plan.report())
    source_id = plan.source_id
    parent, order = hierarchy(corpus.inventory)
    inserted: dict[str, list[uuid.UUID]] = {"node": [], "article": []}
    ids: dict[str, uuid.UUID] = {
        row.key: row.id
        for row in (
            await session.execute(
                select(ConstitutionNode).where(
                    ConstitutionNode.source_id == source_id,
                    ConstitutionNode.superseded_by_id.is_(None),
                )
            )
        ).scalars()
    }
    wanted = set(plan.node_inserts) | set(plan.node_supersedes)
    superseded = set(plan.node_supersedes)
    for record in corpus.nodes:  # printed order: a parent is always inserted before its child
        if record["key"] not in wanted:
            continue
        parent_key = parent[record["key"]]
        new_id, old = uuid.uuid4(), None
        if record["key"] in superseded:
            # the old draft leaves the current set first: one current row per key (unique index)
            old = await session.scalar(
                select(ConstitutionNode).where(
                    ConstitutionNode.source_id == source_id,
                    ConstitutionNode.key == record["key"],
                    ConstitutionNode.superseded_by_id.is_(None),
                )
            )
            assert old is not None and old.verification_status is VerificationStatus.DRAFT
            old.superseded_by_id = new_id
            await session.flush()
        node = ConstitutionNode(
            id=new_id,
            supersedes_id=old.id if old is not None else None,
            source_id=source_id,
            key=record["key"],
            kind=record["kind"],
            ident=record["ident"],
            title=record["title"],
            contents_title=record["contents_title"],
            parent_id=ids[parent_key] if parent_key else None,
            order_index=order[record["key"]],
            legal_status=record["legal_status"],
            official_text=record["official_text"] or None,
            layout=record["layout"],
            indents=_indents(record),
            structure=_structure(record),
            source_pages=_pages(record),
            notes=_notes(record),
            text_sha256=record["text_sha256"],
            verification_status=VerificationStatus.DRAFT,
        )
        session.add(node)
        await session.flush()
        ids[record["key"]] = node.id
        inserted["node"].append(node.id)
    articles = {
        row.number: row
        for row in (
            await session.execute(select(Article).where(Article.source_id == source_id))
        ).scalars()
    }
    new_articles, new_details = set(plan.article_inserts), set(plan.detail_inserts)
    refreshes = set(plan.detail_refreshes)
    details = {
        d.article_id: d for d in (await session.execute(select(ArticleSourceDetail))).scalars()
    }
    for record in corpus.articles:
        number = record["number"]
        row = articles.get(number)
        if number in new_articles:
            row = Article(
                number=number,
                part=record["part"],
                chapter=record["chapter"],
                title=record["title"],
                official_text=record["official_text"] or None,
                simplified_explanation=None,
                key_points=None,
                source_id=source_id,
                verification_status=VerificationStatus.DRAFT,
            )
            session.add(row)
            await session.flush()
            inserted["article"].append(row.id)
        if number in refreshes and row is not None:
            _refresh_detail(details[row.id], record)
        if number in new_details and row is not None:
            parent_key = parent[record["key"]]
            session.add(
                ArticleSourceDetail(
                    article_id=row.id,
                    node_id=ids.get(parent_key) if parent_key else None,
                    order_index=order[record["key"]],
                    legal_status=record["legal_status"],
                    contents_title=record["contents_title"],
                    body_title=record["body_title"],
                    layout=record["layout"],
                    indents=_indents(record),
                    structure=_structure(record),
                    source_pages=_pages(record),
                    notes=_notes(record),
                    text_sha256=record["text_sha256"],
                    extractor_version=EXTRACTOR_VERSION,
                )
            )
    await session.flush()
    return inserted


def _refresh_detail(detail: ArticleSourceDetail, record: Mapping[str, Any]) -> None:
    """Bring a *draft* Article's source detail in line with the extraction (planned only for
    drafts: a reviewed Article's detail is never changed)."""
    detail.contents_title, detail.body_title = record["contents_title"], record["body_title"]
    detail.legal_status, detail.layout = record["legal_status"], record["layout"]
    detail.indents, detail.structure = _indents(record), _structure(record)
    detail.source_pages, detail.notes = _pages(record), _notes(record)
    detail.text_sha256, detail.extractor_version = record["text_sha256"], EXTRACTOR_VERSION


# --- test-only review fixture ---------------------------------------------------------------


def is_test_database(url: str) -> bool:
    return (make_url(url).database or "").endswith("_test")


async def fixture_review(session: AsyncSession, inserted: Mapping[str, Sequence[uuid.UUID]]) -> int:
    """Mark this run's drafts verified by the synthetic fixture user (test databases only)."""
    user = (await session.execute(select(User).where(User.email == FIXTURE_EMAIL))).scalar()
    if user is None:
        user = User(email=FIXTURE_EMAIL, password_hash=UNUSABLE_HASH, display_name="TEST FIXTURE")
        session.add(user)
        await session.flush()
    now = datetime.now(UTC)
    count = 0
    targets: list[tuple[ConstitutionNode | Article | None, ContentType, uuid.UUID]] = [
        (await session.get(ConstitutionNode, i), ContentType.CONSTITUTION_NODE, i)
        for i in inserted["node"]
    ]
    targets += [
        (await session.get(Article, i), ContentType.ARTICLE, i) for i in inserted["article"]
    ]
    layouts = {
        detail.article_id: detail.structure
        for detail in (await session.execute(select(ArticleSourceDetail))).scalars()
        if detail.structure is not None
    }
    for row, content_type, row_id in targets:
        assert row is not None and row.verification_status is VerificationStatus.DRAFT
        row.verification_status = VerificationStatus.VERIFIED
        row.reviewer_id, row.reviewed_at = user.id, now
        structure = row.structure if isinstance(row, ConstitutionNode) else layouts.get(row_id)
        note = FIXTURE_NOTE  # the fixture also approves the layout, labelled the same way
        if structure is not None:
            note += f" {LAYOUT_APPROVAL_MARK}{structure_sha256(structure.model_dump(mode='json'))}"
        session.add(
            ContentReview(
                content_type=content_type,
                content_id=row_id,
                reviewer_id=user.id,
                action=ReviewAction.APPROVED,
                notes=note,
            )  # fmt: skip
        )
        count += 1
    await session.flush()
    return count


# --- command line --------------------------------------------------------------------------


async def _run(args: argparse.Namespace, url: str) -> int:
    corpus = read_corpus()
    read_only = args.dry_run or args.expect_no_changes
    if args.test_fixture_review and not is_test_database(url):
        sys.stderr.write("Refused: --test-fixture-review needs a database named *_test\n")
        return 1
    async with session_scope(url, read_only=read_only) as session:
        plan = await plan_load(session, corpus, supersede_drafts=args.supersede_changed_drafts)
        sys.stdout.write(plan.report())
        if not plan.ok:
            sys.stdout.write("Not loaded.\n")
            return 1
        if plan.detail_refreshes and not args.refresh_draft_details:
            sys.stdout.write(
                "Not loaded: draft details differ from the extraction; review the list above "
                "and rerun with --refresh-draft-details.\n"
            )
            return 1
        if args.expect_no_changes:
            sys.stdout.write("Changes found.\n" if plan.changes else "No changes.\n")
            return 1 if plan.changes else 0
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        inserted = await apply_load(session, corpus, plan)
        reviewed = await fixture_review(session, inserted) if args.test_fixture_review else 0
    sys.stdout.write(
        f"Inserted {len(inserted['node'])} unit(s) and {len(inserted['article'])} Article(s) as "
        f"draft; refreshed {len(plan.detail_refreshes)} draft detail(s); {reviewed} marked "
        "verified by the TEST FIXTURE (not a review).\n"
    )
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-no-changes", action="store_true")
    parser.add_argument("--test-fixture-review", action="store_true")
    parser.add_argument("--refresh-draft-details", action="store_true")
    parser.add_argument("--supersede-changed-drafts", action="store_true")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args, database_url(url)))
    except LoadError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
