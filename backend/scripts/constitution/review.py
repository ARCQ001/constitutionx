"""The whole-Constitution review ledger: check, plan and apply the owner's decisions (ADR 0019).

``backend/data/processed/reviews/constitution.jsonl`` holds one decision per line, written only
by ``scripts/record_owner_decision.py`` from the owner's own words. A decision is about one
``target`` of one record (``key``: ``preamble``, ``part:I``, ``article:21A``, …):

- ``text`` — the official text with everything the reviewer is shown beside it (titles, legal
  status, indents, source pages, notes). ``review_sha256`` is the fingerprint of that view;
- ``explanation`` — one explanation draft; ``review_sha256`` is its ``body_sha256``;
- ``layout`` — a structured reading layout; ``review_sha256`` is ``structure_sha256``. The API
  serves a structured layout only with an approval of that exact structure.

Every decision also carries the ``text_sha256`` it was made on. If the text, the view, the
draft or the layout changes, the decision is stale and refused. Planning reads only; applying
writes only if every decision is valid — one bad decision applies none. An explanation or a
layout waits (reported, not applied, not a problem) until its text is verified, or approved
earlier in the same ledger; it is applied by a later run.

    python -m scripts.constitution.review --check     # ledger vs extraction; no database
    python -m scripts.constitution.review --dry-run   # full plan, read-only
    python -m scripts.constitution.review             # apply every valid decision, or none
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
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import (
    ArticleExplanation,
    ArticleSourceDetail,
    ConstitutionNode,
    ConstitutionNodeExplanation,
)
from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from app.schemas.jsonb.constitution import LAYOUT_APPROVAL_MARK, structure_sha256
from scripts.constitution.explanations import Draft, read_drafts
from scripts.constitution.load import Corpus, _indents, _notes, _pages, read_corpus
from scripts.part_iii.db import database_url, session_scope
from scripts.part_iii.ledger import Email, Hex64, Notes, Utc
from scripts.part_iii.load import find_source
from scripts.part_iii.source import EXPECTED_SHA256, PROCESSED_DIR

LEDGER_PATH = PROCESSED_DIR / "reviews" / "constitution.jsonl"
Target = Literal["text", "explanation", "layout"]
CHECKS: dict[str, tuple[str, ...]] = {
    "text": ("matches_printed_text", "number_and_title_correct", "nothing_added_or_left_out"),
    "explanation": (
        "accurate_to_the_bound_text",
        "conditions_and_exceptions_complete",
        "connections_correct",
        "plain_neutral_and_not_legal_advice",
    ),
    "layout": (
        "layout_matches_the_page",
        "every_word_and_note_kept",
        "relocations_acceptable",
    ),
}
_DECIDED = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
}


class ReviewError(Exception):
    """The ledger cannot be read or applied; nothing is written."""


class ConstitutionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    target: Target
    key: Annotated[str, StringConstraints(pattern=r"^[a-z_]+(:[A-Za-z0-9_/]+)?$", max_length=128)]
    text_sha256: Hex64
    review_sha256: Hex64
    source_sha256: Hex64
    reviewer_email: Email
    reviewed_at: Utc
    decision: Literal["approved", "rejected"]
    notes: Notes
    checks: dict[str, bool]

    @property
    def tag(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return f"[constitution-ledger:{hashlib.sha256(canonical.encode()).hexdigest()[:16]}]"

    @property
    def reviewed(self) -> datetime:
        return datetime.strptime(self.reviewed_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


# --- fingerprints, computed the same way from the extraction and from stored rows ------------


def _sha(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _dump(model: BaseModel | None) -> Any:
    return None if model is None else model.model_dump(mode="json")


def _view(**fields: Any) -> str:
    return _sha(fields)


def record_review_sha256(record: Mapping[str, Any]) -> str:
    """The fingerprint of everything the reviewer is shown for a record's text."""
    return _view(
        key=record["key"],
        title=record["title"],
        contents_title=record["contents_title"],
        body_title=record["body_title"] if record["kind"] == "article" else None,
        legal_status=record["legal_status"],
        text_sha256=record["text_sha256"],
        indents=_dump(_indents(record)),
        source_pages=_dump(_pages(record)),
        notes=_dump(_notes(record)),
    )


def node_review_sha256(node: ConstitutionNode) -> str:
    return _view(
        key=node.key,
        title=node.title,
        contents_title=node.contents_title,
        body_title=None,
        legal_status=node.legal_status,
        text_sha256=node.text_sha256,
        indents=_dump(node.indents),
        source_pages=_dump(node.source_pages),
        notes=_dump(node.notes),
    )


def article_review_sha256(article: Article, detail: ArticleSourceDetail) -> str:
    return _view(
        key=f"article:{article.number}",
        title=article.title,
        contents_title=detail.contents_title,
        body_title=detail.body_title,
        legal_status=detail.legal_status,
        text_sha256=hashlib.sha256((article.official_text or "").encode("utf-8")).hexdigest(),
        indents=_dump(detail.indents),
        source_pages=_dump(detail.source_pages),
        notes=_dump(detail.notes),
    )


def expected_review_sha256(
    target: str, record: Mapping[str, Any], drafts: Mapping[str, Draft]
) -> str | None:
    """What ``review_sha256`` must be for ``target`` of this record today; None if nothing."""
    if target == "text":
        return record_review_sha256(record)
    if target == "layout":
        return None if record["structure"] is None else structure_sha256(record["structure"])
    draft = drafts.get(record["key"])
    return None if draft is None else draft.body_sha256


# --- the ledger, against the extraction alone ------------------------------------------------


def read_ledger(path: Path = LEDGER_PATH) -> list[ConstitutionDecision]:
    if not path.exists():
        return []
    entries: list[ConstitutionDecision] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entries.append(ConstitutionDecision.model_validate_json(line))
        except ValidationError as error:
            fields = sorted({".".join(str(p) for p in item["loc"]) for item in error.errors()})
            raise ReviewError(f"ledger line {number}: invalid {fields}") from None
    return entries


def _check_problems(entry: ConstitutionDecision, now: datetime) -> list[str]:
    problems: list[str] = []
    if entry.source_sha256 != EXPECTED_SHA256:
        problems.append("the source fingerprint is not the approved PDF's")
    names = CHECKS[entry.target]
    if set(entry.checks) != set(names):
        problems.append(f"the checks must be exactly {list(names)}")
    elif entry.decision == "approved" and not all(entry.checks.values()):
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def entry_problems(
    entry: ConstitutionDecision,
    records: Mapping[str, Mapping[str, Any]],
    drafts: Mapping[str, Draft],
    now: datetime,
) -> list[str]:
    """Why a decision cannot be applied to the committed extraction; none if it can. (A draft
    bound to another text never gets here: ``read_drafts`` refuses it.)"""
    record = records.get(entry.key)
    if record is None:
        return ["no such record in the extraction"]
    problems: list[str] = []
    if entry.text_sha256 != record["text_sha256"]:
        problems.append("stale: the text has changed since this decision")
    expected = expected_review_sha256(entry.target, record, drafts)
    if expected is None:
        problems.append(f"the record has no {entry.target} to review")
    elif entry.review_sha256 != expected:
        problems.append(f"stale: the {entry.target} has changed since this decision")
    return problems + _check_problems(entry, now)


def ledger_problems(
    entries: Sequence[ConstitutionDecision],
    corpus: Corpus,
    drafts: Sequence[Draft],
    now: datetime,
) -> list[str]:
    records = {r["key"]: r for r in corpus.records}
    by_key = {d.key: d for d in drafts}
    return [
        f"entry {index} ({entry.target} {entry.key}): {problem}"
        for index, entry in enumerate(entries, start=1)
        for problem in entry_problems(entry, records, by_key, now)
    ]


# --- plan against the database (reads only) --------------------------------------------------


@dataclass(frozen=True, slots=True)
class Planned:
    entry: ConstitutionDecision
    content_type: ContentType
    row_id: uuid.UUID
    reviewer_id: uuid.UUID
    applied: bool


@dataclass
class ReviewPlan:
    decisions: list[Planned] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)  # their text is not verified yet

    def report(self) -> str:
        pending = [d for d in self.decisions if not d.applied]
        lines = [
            f"decisions to apply: {len(pending)}",
            f"already applied: {len(self.decisions) - len(pending)}",
            f"waiting for their text to be verified: {len(self.waiting)}",
            *(f"  {w}" for w in self.waiting),
            f"problems: {len(self.problems)}",
            *(f"  {p}" for p in self.problems),
            *(f"  apply: {d.entry.decision} {d.entry.target} {d.entry.key}" for d in pending),
        ]
        return "\n".join(lines) + "\n"


async def _text_row(
    session: AsyncSession, source_id: uuid.UUID, key: str
) -> tuple[Article | ConstitutionNode | None, str | None]:
    """The stored row for a record's text and the fingerprint of its stored view."""
    if key.startswith("article:"):
        article = (
            await session.execute(
                select(Article).where(
                    Article.source_id == source_id, Article.number == key.removeprefix("article:")
                )
            )
        ).scalar_one_or_none()
        if article is None:
            return None, None
        detail = (
            await session.execute(
                select(ArticleSourceDetail).where(ArticleSourceDetail.article_id == article.id)
            )
        ).scalar_one_or_none()
        return article, None if detail is None else article_review_sha256(article, detail)
    node = (
        await session.execute(
            select(ConstitutionNode).where(
                ConstitutionNode.source_id == source_id,
                ConstitutionNode.key == key,
                ConstitutionNode.superseded_by_id.is_(None),
            )
        )
    ).scalar_one_or_none()
    return node, None if node is None else node_review_sha256(node)


async def _stored_structure_sha(
    session: AsyncSession, row: Article | ConstitutionNode
) -> str | None:
    if isinstance(row, ConstitutionNode):
        structure = row.structure
    else:
        structure = (
            await session.execute(
                select(ArticleSourceDetail.structure).where(
                    ArticleSourceDetail.article_id == row.id
                )
            )
        ).scalar_one_or_none()
    return None if structure is None else structure_sha256(structure.model_dump(mode="json"))


async def _explanation_row(
    session: AsyncSession, row: Article | ConstitutionNode, body_sha256: str
) -> ArticleExplanation | ConstitutionNodeExplanation | None:
    if isinstance(row, Article):
        statement: Any = select(ArticleExplanation).where(
            ArticleExplanation.article_id == row.id,
            ArticleExplanation.body_sha256 == body_sha256,
            ArticleExplanation.superseded_by_id.is_(None),
        )
    else:
        statement = select(ConstitutionNodeExplanation).where(
            ConstitutionNodeExplanation.node_id == row.id,
            ConstitutionNodeExplanation.body_sha256 == body_sha256,
            ConstitutionNodeExplanation.superseded_by_id.is_(None),
        )
    return (await session.execute(statement)).scalars().first()


async def _applied(session: AsyncSession, row_id: uuid.UUID, tag: str) -> bool:
    statement = select(
        exists().where(
            ContentReview.content_id == row_id, ContentReview.notes.contains(tag, autoescape=True)
        )
    )
    return bool(await session.scalar(statement))


@dataclass
class _Target:
    """What one decision would change: its row, type and current status, or why not."""

    row_id: uuid.UUID
    content_type: ContentType
    current: VerificationStatus | None
    problems: list[str]
    waiting: bool = False


async def _target(
    session: AsyncSession,
    entry: ConstitutionDecision,
    row: Article | ConstitutionNode,
    stored_view: str | None,
    text_verified: bool,
) -> _Target:
    is_article = isinstance(row, Article)
    text_type = ContentType.ARTICLE if is_article else ContentType.CONSTITUTION_NODE
    if entry.target == "text":
        stale = stored_view != entry.review_sha256
        problems = ["stale: the stored record is not the reviewed one"] if stale else []
        return _Target(row.id, text_type, row.verification_status, problems)
    waiting = not text_verified
    if entry.target == "layout":
        stale = await _stored_structure_sha(session, row) != entry.review_sha256
        problems = ["stale: the stored layout is not the reviewed one"] if stale else []
        return _Target(row.id, text_type, None, problems, waiting)
    found = await _explanation_row(session, row, entry.review_sha256)
    if found is None:
        return _Target(row.id, text_type, None, ["the reviewed draft is not loaded"], waiting)
    kind = ContentType.ARTICLE_EXPLANATION if is_article else ContentType.NODE_EXPLANATION
    return _Target(found.id, kind, found.verification_status, [], waiting)


async def plan_reviews(
    session: AsyncSession,
    entries: Sequence[ConstitutionDecision],
    corpus: Corpus,
    drafts: Sequence[Draft],
    now: datetime,
) -> ReviewPlan:
    plan = ReviewPlan()
    records = {r["key"]: r for r in corpus.records}
    by_key = {d.key: d for d in drafts}
    source = await find_source(session)
    if source is None:
        plan.problems.append("the approved content_source row is not present")
        return plan
    verified: dict[str, bool] = {}  # text verified now, or approved earlier in this ledger
    for index, entry in enumerate(entries, start=1):
        where = f"entry {index} ({entry.target} {entry.key})"
        problems = entry_problems(entry, records, by_key, now)
        reviewer = (
            await session.execute(select(User).where(User.email == entry.reviewer_email))
        ).scalar_one_or_none()
        if reviewer is None or reviewer.status is not UserStatus.ACTIVE:
            problems.append("the reviewer account does not exist or is not active")
        row, stored_view = await _text_row(session, source.id, entry.key)
        if row is None:
            plan.problems += [f"{where}: {p}" for p in [*problems, "the record is not loaded"]]
            continue
        verified.setdefault(entry.key, row.verification_status is VerificationStatus.VERIFIED)
        target = await _target(session, entry, row, stored_view, verified[entry.key])
        problems += target.problems
        applied = await _applied(session, target.row_id, entry.tag)
        if not applied and target.current is VerificationStatus.VERIFIED:
            problems.append("already verified; a new version needs a new decision")
        plan.problems += [f"{where}: {p}" for p in problems]
        if problems or reviewer is None:
            continue
        if target.waiting and not applied:
            plan.waiting.append(where)
            continue
        plan.decisions.append(
            Planned(entry, target.content_type, target.row_id, reviewer.id, applied)
        )
        if entry.target == "text" and entry.decision == "approved":
            verified[entry.key] = True
    return plan


# --- apply -----------------------------------------------------------------------------------

_MODELS: dict[ContentType, Any] = {
    ContentType.ARTICLE: Article,
    ContentType.CONSTITUTION_NODE: ConstitutionNode,
    ContentType.ARTICLE_EXPLANATION: ArticleExplanation,
    ContentType.NODE_EXPLANATION: ConstitutionNodeExplanation,
}


def _provenance(entry: ConstitutionDecision) -> str:
    mark = f" {LAYOUT_APPROVAL_MARK}{entry.review_sha256}" if entry.target == "layout" else ""
    return (
        f"{entry.tag} target={entry.target} key={entry.key} text_sha256={entry.text_sha256} "
        f"review_sha256={entry.review_sha256} source_sha256={entry.source_sha256} "
        f"reviewed_at={entry.reviewed_at}{mark}"
    )


async def apply_reviews(session: AsyncSession, plan: ReviewPlan) -> int:
    """Apply every pending decision in the caller's transaction; how many were applied."""
    if plan.problems:
        raise ReviewError(plan.report())
    applied = 0
    for planned in (d for d in plan.decisions if not d.applied):
        entry = planned.entry
        action, status = _DECIDED[entry.decision]
        common = {"content_type": planned.content_type, "content_id": planned.row_id,
                  "reviewer_id": planned.reviewer_id, "created_at": entry.reviewed}  # fmt: skip
        rows = [] if entry.target == "layout" else [
            ContentReview(**common, action=ReviewAction.SUBMITTED,
                          notes=f"Submitted from the Constitution review ledger {entry.tag}")
        ]  # fmt: skip
        rows.append(
            ContentReview(**common, action=action, notes=f"{entry.notes}\n{_provenance(entry)}")
        )
        session.add_all(rows)
        if entry.target != "layout":
            row = await session.get_one(_MODELS[planned.content_type], planned.row_id)
            row.verification_status = status
            row.reviewer_id, row.reviewed_at = planned.reviewer_id, entry.reviewed
        await session.flush()
        applied += 1
    return applied


# --- command line ----------------------------------------------------------------------------


async def _run(args: argparse.Namespace, url: str) -> int:
    now = datetime.now(UTC)
    entries = read_ledger()
    corpus = read_corpus()
    drafts, errors = read_drafts()
    if errors:
        sys.stderr.write(f"drafts do not check: {errors[:3]}\n")
        return 1
    problems = ledger_problems(entries, corpus, drafts, now)
    if args.check:
        sys.stdout.write(f"decisions: {len(entries)}; problems: {len(problems)}\n")
        sys.stdout.write("".join(f"  {p}\n" for p in problems))
        return 1 if problems else 0
    async with session_scope(url, read_only=args.dry_run) as session:
        plan = await plan_reviews(session, entries, corpus, drafts, now)
        sys.stdout.write(plan.report())
        if plan.problems:
            sys.stdout.write("Nothing applied.\n")
            return 1
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        count = await apply_reviews(session, plan)
    sys.stdout.write(f"Applied {count} decision(s).\n")
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args, database_url(url)))
    except ReviewError as error:
        sys.stderr.write(f"{error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
