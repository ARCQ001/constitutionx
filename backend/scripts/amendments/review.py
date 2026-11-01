"""Applying the owner's Amendment Act decisions — migration 0014; the content-governance pattern.

Run from ``backend/``::

    python -m scripts.amendments.review check
    python -m scripts.amendments.review apply --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.amendments.review apply --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo

``check`` validates the ledger against the committed extraction and touches no database.
``apply`` acts on every decision not applied yet (its tag absent from ``content_review``), in
ledger order, in one transaction: an approval sets the stored Act ``verified`` with the
reviewer and the time of the decision; a rejection sets it ``rejected``. Each appends
``submitted`` and its action to ``content_review`` with the decision's tag, so a second run
applies nothing. Only a verified Act is served (the API's rule), with its sections, provision
links, bookmarks and offline copy.

Refused, with nothing written: any ledger problem (a stale fingerprint included); an Act that
is not loaded yet (load it as a draft first with ``scripts.amendments.load``); a stored Act
whose text, file, sections or provision links differ from the version the decision is bound
to; a reviewer who is not an active account. The disposable test database is refused for
writes (as for every content tool). Exit status: 0 done; 1 refused or a problem.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.amendment import AmendmentAct, AmendmentActProvision, AmendmentActSection
from app.db.models.content import ContentReview
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.amendments.ledger import (
    TAG_PREFIX,
    ActDecision,
    AmendmentLedgerError,
    ledger_problems,
    read_extraction,
    read_ledger,
)
from scripts.part_iii.db import session_scope
from scripts.quiz.target import TargetError, resolve_target

_ACTION = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
}


@dataclass
class ReviewPlan:
    apply: list[ActDecision] = field(default_factory=list)
    applied: list[ActDecision] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


async def _stored(session: AsyncSession, number: int, *, lock: bool = False) -> AmendmentAct | None:
    statement = select(AmendmentAct).where(
        AmendmentAct.number == number,
        AmendmentAct.language == "en",
        AmendmentAct.superseded_by_id.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    return (await session.execute(statement)).scalar_one_or_none()


async def _matches(session: AsyncSession, act: AmendmentAct, record: Mapping[str, Any]) -> bool:
    """Whether the stored Act is the extracted version: text, file, sections and links."""
    if act.text_sha256 != record["text_sha256"] or act.file_sha256 != record["file_sha256"]:
        return False
    sections = (
        (
            await session.execute(
                select(AmendmentActSection)
                .where(AmendmentActSection.act_id == act.id)
                .order_by(AmendmentActSection.ordinal)
            )
        )
        .scalars()
        .all()
    )
    stored = [
        (s.ordinal, s.number, s.heading, s.text_sha256, s.pdf_page_first, s.pdf_page_last)
        for s in sections
    ]
    wanted = [
        (
            s["ordinal"],
            s["number"],
            s["heading"],
            s["text_sha256"],
            s["pdf_page_first"],
            s["pdf_page_last"],
        )
        for s in record["sections"]
    ]
    if stored != wanted:
        return False
    ordinal = {s.id: s.ordinal for s in sections}
    links = (
        (
            await session.execute(
                select(AmendmentActProvision).where(
                    AmendmentActProvision.section_id.in_(list(ordinal))
                )
            )
        )
        .scalars()
        .all()
    )
    stored_links = sorted((ordinal[p.section_id], p.target_key, p.effect) for p in links)
    wanted_links = sorted(
        (s["ordinal"], p["target_key"], p["effect"])
        for s in record["sections"]
        for p in s["provisions"]
    )
    return stored_links == wanted_links


async def _tags(session: AsyncSession, act_id: uuid.UUID) -> set[str]:
    notes = (
        await session.execute(
            select(ContentReview.notes).where(
                ContentReview.content_type == ContentType.AMENDMENT_ACT,
                ContentReview.content_id == act_id,
            )
        )
    ).scalars()
    return {n.split("]", 1)[0] + "]" for n in notes if n and n.startswith(TAG_PREFIX)}


async def plan_reviews(
    session: AsyncSession,
    entries: Sequence[ActDecision],
    records: Mapping[int, Mapping[str, Any]],
    now: datetime | None = None,
) -> ReviewPlan:
    plan = ReviewPlan(problems=ledger_problems(entries, records, now or datetime.now(UTC)))
    if plan.problems:
        return plan
    pending = False
    for entry in entries:
        where = f"Act {entry.act_number}"
        act = await _stored(session, entry.act_number)
        if act is None:
            plan.problems.append(f"{where}: not loaded yet (load it as a draft first)")
            continue
        if entry.tag in await _tags(session, act.id):
            if pending:
                plan.problems.append(f"{where}: applied after an unapplied decision")
            plan.applied.append(entry)
            continue
        pending = True
        if not await _matches(session, act, records[entry.act_number]):
            plan.problems.append(
                f"{where}: the stored Act differs from the version the decision is bound to"
            )
        reviewer = (
            await session.execute(select(User).where(User.email == entry.reviewer_email))
        ).scalar_one_or_none()
        if reviewer is None or reviewer.status != UserStatus.ACTIVE:
            plan.problems.append(f"{where}: the reviewer is not an active account")
        plan.apply.append(entry)
    return plan


async def apply_reviews(session: AsyncSession, plan: ReviewPlan) -> int:
    """Writes the planned decisions; returns how many were applied."""
    if plan.problems:
        raise ValueError("a plan with problems is never applied")
    for entry in plan.apply:
        act = await _stored(session, entry.act_number, lock=True)
        assert act is not None  # checked by the plan
        reviewer_id = (
            await session.execute(select(User.id).where(User.email == entry.reviewer_email))
        ).scalar_one()
        action, status = _ACTION[entry.decision]
        act.verification_status = status
        act.reviewer_id = reviewer_id
        act.reviewed_at = entry.reviewed
        for step in (ReviewAction.SUBMITTED, action):
            session.add(
                ContentReview(
                    content_type=ContentType.AMENDMENT_ACT,
                    content_id=act.id,
                    reviewer_id=reviewer_id,
                    action=step,
                    notes=f"{entry.tag} {entry.notes}",
                )
            )
        await session.flush()
    return len(plan.apply)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "apply"])
    parser.add_argument("--database-url-env")
    parser.add_argument("--expect-database")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


async def _connected(url: str, dry_run: bool) -> int:
    entries, records = read_ledger(), read_extraction()
    async with session_scope(url, read_only=dry_run) as session:
        plan = await plan_reviews(session, entries, records)
        for problem in plan.problems:
            sys.stdout.write(f"PROBLEM: {problem}\n")
        sys.stdout.write(f"to apply: {len(plan.apply)} | already applied: {len(plan.applied)}\n")
        if plan.problems:
            sys.stdout.write("Nothing written.\n")
            return 1
        if dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        count = await apply_reviews(session, plan)
        sys.stdout.write(f"Applied {count} decision(s).\n")
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        if args.command == "check":
            problems = ledger_problems(read_ledger(), read_extraction(), datetime.now(UTC))
            for problem in problems:
                sys.stdout.write(f"PROBLEM: {problem}\n")
            sys.stdout.write("ledger: ok\n" if not problems else "ledger: refused\n")
            return 1 if problems else 0
        if not args.database_url_env:
            raise TargetError("--database-url-env is required")
        target = resolve_target(args.database_url_env, args.expect_database, write=not args.dry_run)
        sys.stdout.write(target.describe() + "\n")
    except (AmendmentLedgerError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_connected(target.url, args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
