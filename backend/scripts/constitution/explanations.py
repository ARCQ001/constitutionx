"""Explanation drafts for the whole Constitution: check, review sheet and load (ADR 0019).

Drafts live in ``data/processed/explanations/en/*.json`` (one file per batch). Each is
written for one *text* — an Article, or the Preamble, a Schedule or a Schedule part (owner
instruction 2026-10-28; long Schedules explain their major sections in ``sections``). It
carries the ``text_sha256`` of the official text it explains, so a changed text can never keep
an old explanation silently. They are learning content, not official text, and nothing here
marks one reviewed.

``check`` refuses a draft that:

- names an Article the inventory does not have, or one printed as omitted;
- was written for a different text (``text_sha256`` differs from the extraction);
- does not have every part (goal, explanation, who, conditions, example or null,
  connections, recap) in the ``ExplanationBody`` shape;
- links a provision the inventory does not have, or links itself;
- cites case law (a "v." between names, a law-report citation, or "held in" a decision) — the
  owner's rule: no unsupported case law;
- states its example without saying it is hypothetical (the reader labels it; the text must
  not present it as a real event).

``load`` inserts each checked draft as a ``draft`` version — ``article_explanation`` for the
current Article row, ``constitution_node_explanation`` for the current unit row — only when
that exact body is not already stored; a second run changes nothing.
``--test-fixture-review`` (``*_test`` databases only) marks this run's drafts verified by the
TEST FIXTURE user, as the corpus loader does.

    python -m scripts.constitution.explanations stamp      # record the text each draft explains
    python -m scripts.constitution.explanations check
    python -m scripts.constitution.explanations sheet      # writes the review packet
    python -m scripts.constitution.explanations load [--dry-run] [--test-fixture-review]
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import (
    ArticleExplanation,
    ConstitutionNode,
    ConstitutionNodeExplanation,
)
from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, VerificationStatus
from app.schemas.jsonb.constitution import ExplanationBody
from scripts.constitution.extract import OUTPUT_NAME as TEXT_NAME
from scripts.constitution.inventory import OUTPUT_NAME as INVENTORY_NAME
from scripts.part_iii.db import database_url, session_scope
from scripts.part_iii.load import find_source
from scripts.part_iii.source import PROCESSED_DIR

DRAFTS_DIR = PROCESSED_DIR / "explanations" / "en"
SHEET_PATH = PROCESSED_DIR / "reviews" / "explanations_review_sheet.md"
LANGUAGE = "en"
# A case citation: "Name v. Name" / "Name vs Name" (case-sensitive, so "Chapter V of" is not one),
# a law-report citation, or "held in"/"ruled in" naming a decision. "Judgment" alone is not:
# the Constitution's own appeal Articles use it ("judgment, decree or final order").
_CASE_LAW = re.compile(
    r"\b[A-Z][a-z]+ (?:v\.|vs\.?) [A-Z]|\bAIR \d{4}|\bSCC\b|\bS\.C\.R\.|\b(?:held|ruled) in\b"
)
_HYPOTHETICAL = re.compile(r"\b(suppose|imagine|hypothetical|say|if)\b", re.I)
EXPLAINED_UNITS = frozenset({"preamble", "schedule", "schedule_part"})


class ExplanationError(Exception):
    pass


@dataclass(frozen=True)
class Draft:
    key: str
    number: str | None  # None for a unit (Preamble, Schedule, Schedule part)
    text_sha256: str
    body: ExplanationBody
    batch: str

    @property
    def body_sha256(self) -> str:
        # an Article body has no ``sections``: left out, so its fingerprint is unchanged
        dumped = self.body.model_dump(exclude={"sections"} if self.body.sections is None else None)
        canonical = json.dumps(dumped, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _texts() -> dict[str, dict[str, Any]]:
    lines = (PROCESSED_DIR / TEXT_NAME).read_text(encoding="utf-8").splitlines()
    return {r["key"]: r for r in (json.loads(line) for line in lines)}


def _keys() -> set[str]:
    inventory = json.loads((PROCESSED_DIR / INVENTORY_NAME).read_text(encoding="utf-8"))
    return {e["key"] for e in inventory["entries"]}


def problems(raw: Mapping[str, Any], texts: Mapping[str, Any], keys: set[str]) -> list[str]:
    """Everything wrong with one draft record; empty when it may be loaded as a draft."""
    found: list[str] = []
    key = str(raw.get("key", ""))
    record = texts.get(key)
    if record is None or (record["kind"] != "article" and record["kind"] not in EXPLAINED_UNITS):
        return [f"{key}: not an Article, the Preamble, a Schedule or a Schedule part"]
    if record["legal_status"] == "omitted":
        found.append(f"{key}: printed as omitted — no explanation is written for it")
    if raw.get("text_sha256") != record["text_sha256"]:
        found.append(f"{key}: written for a different text (text_sha256)")
    try:
        body = ExplanationBody.model_validate(raw.get("body"))
    except ValidationError as error:
        return [*found, f"{key}: body is not an ExplanationBody ({error.error_count()} errors)"]
    return [*found, *_body_problems(key, body, keys)]


def _body_problems(key: str, body: ExplanationBody, keys: set[str]) -> list[str]:
    found: list[str] = []
    for connection in body.connections:
        if connection.ref not in keys:
            found.append(f"{key}: links {connection.ref}, which the inventory does not have")
        if connection.ref == key:
            found.append(f"{key}: links itself")
    reasons = [connection.why for connection in body.connections]
    sections = [f"{s.heading} {s.explanation}" for s in body.sections or ()]
    words = " ".join([body.goal, body.explanation, *body.who, *body.conditions,
                      body.example or "", body.recap, *reasons, *sections])  # fmt: skip
    if citation := _CASE_LAW.search(words):
        found.append(f"{key}: cites case law ({citation.group(0)!r})")
    if body.example is not None and not _HYPOTHETICAL.search(body.example):
        found.append(f"{key}: the example does not read as hypothetical")
    for name, value in (("goal", body.goal), ("explanation", body.explanation),
                        ("recap", body.recap)):  # fmt: skip
        if len(value.strip()) < 20:
            found.append(f"{key}: {name} is too short to help")
    return found


def stamp(directory: Path = DRAFTS_DIR) -> int:
    """Writes the current text's hash into drafts that have none yet (the text the author read
    while writing). A hash already present is never changed: a changed text must fail check."""
    texts = _texts()
    stamped = 0
    for path in sorted(directory.glob("*.json")):
        records = json.loads(path.read_text(encoding="utf-8"))
        for raw in records:
            if "text_sha256" not in raw and raw.get("key") in texts:
                raw["text_sha256"] = texts[raw["key"]]["text_sha256"]
                stamped += 1
        path.write_text(
            json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
    return stamped


def read_drafts(directory: Path = DRAFTS_DIR) -> tuple[list[Draft], list[str]]:
    texts, keys = _texts(), _keys()
    drafts: list[Draft] = []
    errors: list[str] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        for raw in json.loads(path.read_text(encoding="utf-8")):
            if raw.get("key") in seen:
                errors.append(f"{raw.get('key')}: drafted twice ({path.name})")
                continue
            seen.add(str(raw.get("key")))
            found = problems(raw, texts, keys)
            if found:
                errors += found
                continue
            drafts.append(
                Draft(
                    key=raw["key"],
                    number=texts[raw["key"]]["number"],
                    text_sha256=raw["text_sha256"],
                    body=ExplanationBody.model_validate(raw["body"]),
                    batch=path.stem,
                )
            )
    return drafts, errors


def coverage(drafts: Sequence[Draft]) -> dict[str, int]:
    """Substantive Articles (text printed), and the Preamble, Schedules and Schedule parts with
    text printed, and how many of each have a checked draft."""
    texts = _texts()
    printed = {k: r for k, r in texts.items() if r["legal_status"] != "omitted"}
    substantive = {k for k, r in printed.items() if r["kind"] == "article"}
    units = {k for k, r in printed.items() if r["kind"] in EXPLAINED_UNITS}
    keys = {d.key for d in drafts}
    return {"substantive": len(substantive), "drafted": len(keys & substantive),
            "missing": len(substantive - keys), "units": len(units),
            "units_drafted": len(keys & units), "units_missing": len(units - keys)}  # fmt: skip


# --- review packet ------------------------------------------------------------------------


def sheet(drafts: Sequence[Draft]) -> str:
    texts = _texts()
    lines = [
        "# Explanation drafts — review packet",
        "",
        "Learning content written for the official text shown with it. **Nothing here is "
        "reviewed.** Each draft is tied to the exact text by `text_sha256` and identified for "
        "review by `body_sha256`; a decision is recorded only by the owner, through "
        "`scripts/record_owner_decision.py`, never by the drafter.",
        "",
        f"Coverage: {coverage(drafts)}",
        "",
    ]
    for draft in drafts:
        record, body = texts[draft.key], draft.body
        name = f"Article {draft.number}" if draft.number else draft.key
        lines += [
            f"## {name} — {record['title']}",
            "",
            f"- batch `{draft.batch}`; text_sha256 `{draft.text_sha256}`; "
            f"body_sha256 `{draft.body_sha256}`; PDF pages {record['source_pages']['pdf']}",
            "",
            "**Official text**",
            "",
            *[f"> {line}" if line else ">" for line in record["official_text"].split("\n")],
            "",
            f"**Goal.** {body.goal}",
            "",
            f"**Explanation.** {body.explanation}",
            "",
            "**Who it concerns.** " + "; ".join(body.who),
            "",
            "**Conditions, limits, exceptions.**",
            *[f"- {c}" for c in body.conditions],
            "",
            f"**Hypothetical example.** {body.example or '(none)'}",
            "",
            "**Connections.** "
            + ("; ".join(f"{c.ref} — {c.why}" for c in body.connections) or "(none)"),
            "",
            *[f"**{s.heading}.** {s.explanation}\n" for s in body.sections or ()],
            f"**Recap.** {body.recap}",
            "",
        ]
    return "\n".join(lines) + "\n"


# --- load ---------------------------------------------------------------------------------


Explanation = ArticleExplanation | ConstitutionNodeExplanation


async def plan_and_load(
    session: AsyncSession, drafts: Sequence[Draft], *, apply: bool
) -> tuple[list[str], list[str], list[Explanation]]:
    """(inserts, unchanged-or-skipped, rows inserted). Skips a draft whose row's text is not
    the one it was written for."""
    source = await find_source(session)
    if source is None:
        raise ExplanationError("the approved content_source row is not present")
    articles = {
        a.number: a
        for a in (
            await session.execute(
                select(Article).where(
                    Article.source_id == source.id, Article.superseded_by_id.is_(None)
                )
            )
        ).scalars()
    }
    nodes = {
        n.key: n
        for n in (
            await session.execute(
                select(ConstitutionNode).where(
                    ConstitutionNode.source_id == source.id,
                    ConstitutionNode.superseded_by_id.is_(None),
                )
            )
        ).scalars()
    }
    inserts: list[str] = []
    skipped: list[str] = []
    rows: list[Explanation] = []
    for draft in drafts:
        target = articles.get(draft.number) if draft.number else nodes.get(draft.key)
        if target is None:
            skipped.append(f"{draft.key}: no row")
            continue
        text = (target.official_text or "").encode("utf-8")
        if hashlib.sha256(text).hexdigest() != draft.text_sha256:
            skipped.append(f"{draft.key}: stored text differs from the drafted one")
            continue
        stored = await _stored(session, draft, target.id)
        if any(sha == draft.body_sha256 for sha, _ in stored):
            skipped.append(f"{draft.key}: unchanged")
            continue
        inserts.append(draft.key)
        if apply:
            row: Explanation
            common = {
                "language": LANGUAGE,
                "version": max((v for _, v in stored), default=0) + 1,
                "body": draft.body,
                "body_sha256": draft.body_sha256,
                "source_id": source.id,
                "verification_status": VerificationStatus.DRAFT,
            }
            if draft.number:
                row = ArticleExplanation(article_id=target.id, **common)
            else:
                row = ConstitutionNodeExplanation(node_id=target.id, **common)
            session.add(row)
            rows.append(row)
    if apply:
        await session.flush()
    return inserts, skipped, rows


async def _stored(session: AsyncSession, draft: Draft, owner: Any) -> list[tuple[str, int]]:
    """The fingerprints and versions already stored for the draft's Article or unit."""
    if draft.number:
        query = select(ArticleExplanation.body_sha256, ArticleExplanation.version).where(
            ArticleExplanation.article_id == owner, ArticleExplanation.language == LANGUAGE
        )
    else:
        query = select(
            ConstitutionNodeExplanation.body_sha256, ConstitutionNodeExplanation.version
        ).where(
            ConstitutionNodeExplanation.node_id == owner,
            ConstitutionNodeExplanation.language == LANGUAGE,
        )
    return [(sha, version) for sha, version in (await session.execute(query)).all()]


async def fixture_review_explanations(session: AsyncSession, rows: Sequence[Explanation]) -> int:
    from datetime import UTC, datetime

    from app.db.models.identity import User
    from scripts.constitution.load import FIXTURE_EMAIL, FIXTURE_NOTE, UNUSABLE_HASH

    user = (await session.execute(select(User).where(User.email == FIXTURE_EMAIL))).scalar()
    if user is None:
        user = User(email=FIXTURE_EMAIL, password_hash=UNUSABLE_HASH, display_name="TEST FIXTURE")
        session.add(user)
        await session.flush()
    now = datetime.now(UTC)
    for row in rows:
        row.verification_status = VerificationStatus.VERIFIED
        row.reviewer_id, row.reviewed_at = user.id, now
        session.add(
            ContentReview(
                content_type=ContentType.ARTICLE_EXPLANATION
                if isinstance(row, ArticleExplanation)
                else ContentType.NODE_EXPLANATION,
                content_id=row.id,
                reviewer_id=user.id,
                action=ReviewAction.APPROVED,
                notes=FIXTURE_NOTE,
            )  # fmt: skip
        )
    await session.flush()
    return len(rows)


async def _load(args: argparse.Namespace, url: str, drafts: Sequence[Draft]) -> int:
    from scripts.constitution.load import is_test_database

    if args.test_fixture_review and not is_test_database(url):
        sys.stderr.write("Refused: --test-fixture-review needs a database named *_test\n")
        return 1
    async with session_scope(url, read_only=args.dry_run) as session:
        inserts, skipped, rows = await plan_and_load(session, drafts, apply=not args.dry_run)
        reviewed = await fixture_review_explanations(session, rows) if (
            args.test_fixture_review and not args.dry_run
        ) else 0  # fmt: skip
        total = (await session.scalar(select(func.count()).select_from(ArticleExplanation))) or 0
        total += (
            await session.scalar(select(func.count()).select_from(ConstitutionNodeExplanation))
        ) or 0
    sys.stdout.write(
        f"insert as draft: {len(inserts)}; skipped: {len(skipped)}; stored now: {total}; "
        f"marked verified by the TEST FIXTURE (not a review): {reviewed}\n"
    )
    for line in skipped[:20]:
        sys.stdout.write(f"  {line}\n")
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["stamp", "check", "sheet", "load"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--test-fixture-review", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "stamp":
        sys.stdout.write(f"stamped {stamp()} draft(s)\n")
    drafts, errors = read_drafts()
    for error in errors:
        sys.stderr.write(f"problem: {error}\n")
    sys.stdout.write(f"checked drafts: {len(drafts)}; coverage: {coverage(drafts)}\n")
    if errors:
        return 1
    if args.command == "sheet":
        SHEET_PATH.write_text(sheet(drafts), encoding="utf-8", newline="\n")
        sys.stdout.write(f"wrote {SHEET_PATH.name}\n")
    elif args.command == "load":
        return asyncio.run(_load(args, database_url(url), drafts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
