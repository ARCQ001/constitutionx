"""Applying the Part III review ledger (ADR 0012, A5; REQ-CNT-002/006/009, REQ-REV-002/005).

Planning reads only; applying writes only what the plan allows, and only if
every decision in the ledger is valid — one bad decision applies none.

A decision is valid when, besides the ledger checks (``ledger.entry_problems``):

- ``reviewer_email`` is an existing, active app account (REQ-CNT-009: a real
  reviewer); the extraction's author is never an account, so author ≠
  reviewer holds (REQ-REV-002);
- the Article is loaded, and the stored text has the reviewed fingerprint —
  a decision on any other text is stale (OA17);
- the Article is not already verified: a verified Article is never
  re-decided (a new text needs a new version).

Applying a decision follows the state machine (REQ-CNT-002) and appends one
``content_review`` row per transition (REQ-CNT-006), both dated
``reviewed_at`` and carrying the decision's ledger tag: ``submitted`` (draft
or rejected → in review), then ``approved`` (→ verified, with ``reviewer_id``
and ``reviewed_at`` set) or ``rejected`` (→ rejected). The decision row's
notes are the reviewer's notes followed by the fingerprints and pages it was
made on. A decision whose tag is already stored is skipped, so applying the
ledger again changes nothing.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.part_iii.artifact import Artifact
from scripts.part_iii.ledger import LedgerEntry, entry_problems
from scripts.part_iii.load import find_source, stored_articles

_DECIDED = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
}


class ReviewError(Exception):
    """The ledger cannot be applied; nothing is written."""


@dataclass(frozen=True, slots=True)
class Decision:
    """A valid decision, ready to apply, or already applied."""

    entry: LedgerEntry
    article_id: uuid.UUID
    reviewer_id: uuid.UUID
    applied: bool


@dataclass
class ReviewPlan:
    decisions: list[Decision] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def report(self) -> str:
        pending = [d for d in self.decisions if not d.applied]
        lines = [
            f"decisions to apply: {len(pending)}",
            f"already applied: {len(self.decisions) - len(pending)}",
            f"problems: {len(self.problems)}",
            *(f"  {problem}" for problem in self.problems),
        ]
        return "\n".join(lines) + "\n"


def text_sha256(text: str | None) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


async def _reviewer(session: AsyncSession, email: str) -> User | None:
    return (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()


async def _applied(session: AsyncSession, article_id: uuid.UUID, entry: LedgerEntry) -> bool:
    statement = select(
        exists().where(
            ContentReview.content_type == ContentType.ARTICLE,
            ContentReview.content_id == article_id,
            ContentReview.notes.contains(entry.tag, autoescape=True),
        )
    )
    return bool(await session.scalar(statement))


async def _check(
    session: AsyncSession, entry: LedgerEntry, row: Article | None, status: dict[uuid.UUID, str]
) -> tuple[list[str], User | None, bool]:
    reviewer = await _reviewer(session, entry.reviewer_email)
    problems: list[str] = []
    if reviewer is None or reviewer.status is not UserStatus.ACTIVE:
        problems.append("the reviewer account does not exist or is not active")
    if row is None:
        return [*problems, "the Article is not loaded"], reviewer, False
    if text_sha256(row.official_text) != entry.text_sha256:
        problems.append("stale: the stored text is not the reviewed text")
    applied = await _applied(session, row.id, entry)
    if not applied and status[row.id] == VerificationStatus.VERIFIED.value:
        problems.append("the Article is already verified")
    return problems, reviewer, applied


async def plan_reviews(
    session: AsyncSession, artifact: Artifact, entries: Sequence[LedgerEntry], now: datetime
) -> ReviewPlan:
    plan = ReviewPlan()
    source = await find_source(session)
    rows = {} if source is None else await stored_articles(session, source.id)
    status = {row.id: row.verification_status.value for row in rows.values()}
    for index, entry in enumerate(entries, start=1):
        where = f"entry {index} (Article {entry.article})"
        problems = entry_problems(entry, artifact, now)
        row = rows.get(entry.article)
        more, reviewer, applied = await _check(session, entry, row, status)
        problems += more
        plan.problems += [f"{where}: {problem}" for problem in problems]
        if problems or row is None or reviewer is None:
            continue
        plan.decisions.append(Decision(entry, row.id, reviewer.id, applied))
        if not applied:
            status[row.id] = _DECIDED[entry.decision][1].value
    return plan


def _provenance(entry: LedgerEntry) -> str:
    first, last = entry.printed_pages
    return (
        f"{entry.tag} text_sha256={entry.text_sha256} source_sha256={entry.source_sha256} "
        f"printed_pages={first}-{last} reviewed_at={entry.reviewed_at}"
    )


async def apply_reviews(
    session: AsyncSession, plan: ReviewPlan, ledger_name: str = "Part III"
) -> int:
    """Apply every pending decision in the caller's transaction; how many were applied."""
    if plan.problems:
        raise ReviewError(plan.report())
    applied = 0
    for decision in (d for d in plan.decisions if not d.applied):
        entry, action_status = decision.entry, _DECIDED[decision.entry.decision]
        row = await session.get_one(Article, decision.article_id)
        common = {"content_type": ContentType.ARTICLE, "content_id": row.id}
        session.add_all(
            [
                ContentReview(
                    **common,
                    reviewer_id=decision.reviewer_id,
                    action=ReviewAction.SUBMITTED,
                    notes=f"Submitted from the {ledger_name} review ledger {entry.tag}",
                    created_at=entry.reviewed,
                ),
                ContentReview(
                    **common,
                    reviewer_id=decision.reviewer_id,
                    action=action_status[0],
                    notes=f"{entry.notes}\n{_provenance(entry)}",
                    created_at=entry.reviewed,
                ),
            ]
        )
        row.verification_status = action_status[1]
        row.reviewer_id = decision.reviewer_id
        row.reviewed_at = entry.reviewed
        await session.flush()
        applied += 1
    return applied
