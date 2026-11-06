"""Publishing Amendment Acts through the owner's ledger — migration 0014, the content-governance
pattern (``scripts/amendments/ledger.py``, ``scripts/amendments/review.py``).

Each test runs in a rolled-back transaction on the guarded test database. The Acts are the
committed extraction, loaded as drafts by the real loader. Decisions are synthetic
(``*@example.test``) and built here: the committed ledger is never written.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models.amendment import AmendmentAct, AmendmentActSection
from app.db.models.content import ContentReview
from app.db.models.enums import ContentType, UserStatus, VerificationStatus
from app.repositories.amendment_repo import AmendmentRepository
from app.services.amendment_service import AmendmentService
from scripts.amendments.ledger import ActDecision, Checks, review_fingerprint
from scripts.amendments.load import load
from scripts.amendments.review import apply_reviews, plan_reviews
from tests.database.test_quiz_tools import reviewer

EXTRACTION = Path(__file__).parents[2] / "data" / "processed" / "amendment_acts.jsonl"
RECORDS = {
    int(r["number"]): r
    for r in (json.loads(line) for line in EXTRACTION.read_text(encoding="utf-8").splitlines())
}
NOW = datetime(2026, 11, 1, 12, 0, 0, tzinfo=UTC)
ALL = Checks(
    text_matches_the_official_file=True,
    sections_and_headings_correct=True,
    provision_links_correct=True,
    source_defects_disclosed=True,
)


def decision(number: int = 94, outcome: str = "approved", **changes: Any) -> ActDecision:
    record = RECORDS[number]
    values: dict[str, Any] = {
        "act_number": number,
        "review_sha256": review_fingerprint(record),
        "file_sha256": record["file_sha256"],
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-11-01T10:00:00Z",
        "decision": outcome,
        "checks": ALL,
        "notes": "Synthetic test decision.",
        **changes,
    }
    return ActDecision.model_validate(values)


async def drafts(session: AsyncSession, numbers: list[int] | None = None) -> None:
    records = [RECORDS[n] for n in (numbers or sorted(RECORDS))]
    report, _ = await load(session, records)
    assert report.conflicts == [] and report.skipped == {}


async def review(session: AsyncSession, entries: list[ActDecision]) -> tuple[int, list[str]]:
    plan = await plan_reviews(session, entries, RECORDS, NOW)
    if plan.problems:
        return 0, plan.problems
    return await apply_reviews(session, plan), []


def service(session: AsyncSession) -> AmendmentService:
    return AmendmentService(AmendmentRepository(session))


async def act(session: AsyncSession, number: int) -> AmendmentAct:
    found = await session.scalar(select(AmendmentAct).where(AmendmentAct.number == number))
    assert found is not None
    return found


async def test_an_exact_version_approval_serves_that_act_and_no_other(
    session: AsyncSession,
) -> None:
    reviewer_id = await reviewer(session)
    await drafts(session, [7, 94, 96])

    assert await review(session, [decision(94)]) == (1, [])

    served = (await service(session).acts()).acts
    assert [a.number for a in served] == [94]  # Acts 7 and 96 stay drafts
    stored = await act(session, 94)
    assert stored.verification_status is VerificationStatus.VERIFIED
    assert (stored.reviewer_id, stored.reviewed_at) == (
        reviewer_id,
        datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
    )
    rows = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(
            ContentReview.content_type == ContentType.AMENDMENT_ACT,
            ContentReview.content_id == stored.id,
        )
    )
    assert rows == 2  # submitted, approved
    with pytest.raises(AppError):
        await service(session).act((await act(session, 96)).id)


async def test_a_published_act_keeps_its_sections_links_bookmark_and_offline_copy(
    session: AsyncSession,
) -> None:
    await reviewer(session)
    await drafts(session, [7, 94])
    await review(session, [decision(7), decision(94, reviewed_at="2026-11-01T10:05:00Z")])
    user_id = await reviewer_user(session)

    record = RECORDS[7]
    detail = await service(session).act((await act(session, 7)).id)
    assert [s.number for s in detail.sections] == [s["number"] for s in record["sections"]]
    assert [s.heading for s in detail.sections] == [s["heading"] for s in record["sections"]]
    assert [len(s.provisions) for s in detail.sections] == [
        len(s["provisions"]) for s in record["sections"]
    ]
    assert detail.sections[1].provisions[0].target_key == "article:1"
    pack = await service(session).offline_pack()
    assert sorted(a.number for a in pack.acts) == [7, 94]
    assert all(len(a.sections) == len(RECORDS[a.number]["sections"]) for a in pack.acts)

    saved = await service(session).add_bookmark(user_id, detail.id)
    assert saved.act.number == 7
    assert [b.act.number for b in await service(session).bookmarks(user_id)] == [7]


async def reviewer_user(session: AsyncSession) -> uuid.UUID:
    """The synthetic reviewer, reused as a reader for the bookmark."""
    from app.db.models.identity import User

    found = await session.scalar(select(User.id).where(User.email == "reviewer@example.test"))
    assert found is not None
    return found


async def test_publishing_is_idempotent(session: AsyncSession) -> None:
    await reviewer(session)
    await drafts(session, [94])

    assert await review(session, [decision(94)]) == (1, [])
    plan = await plan_reviews(session, [decision(94)], RECORDS, NOW)

    assert (len(plan.apply), len(plan.applied), plan.problems) == (0, 1, [])


async def test_stale_unchecked_or_unknown_decisions_refuse_everything(
    session: AsyncSession,
) -> None:
    await reviewer(session)
    await drafts(session, [94, 96])
    stale = decision(94, review_sha256="0" * 64)
    unchecked = decision(96, checks=ALL.model_copy(update={"provision_links_correct": False}))

    for entries, words in (
        ([stale], "stale"),
        ([unchecked], "every check"),
        ([decision(94, file_sha256="1" * 64)], "file fingerprint"),
        ([decision(94), decision(94, reviewed_at="2026-11-01T11:00:00Z")], "after the approval"),
    ):
        applied, problems = await review(session, entries)
        assert applied == 0 and any(words in p for p in problems), problems
    assert (await act(session, 94)).verification_status is VerificationStatus.DRAFT
    assert (await service(session).acts()).acts == []


async def test_a_draft_unlike_the_decided_version_or_not_loaded_is_refused(
    session: AsyncSession,
) -> None:
    await reviewer(session)
    await drafts(session, [94])
    stored = await act(session, 94)
    await session.execute(
        update(AmendmentActSection)
        .where(AmendmentActSection.act_id == stored.id, AmendmentActSection.ordinal == 2)
        .values(text_sha256="f" * 64)
    )

    applied, problems = await review(session, [decision(94)])
    assert applied == 0 and any("differs" in p for p in problems)

    applied, problems = await review(session, [decision(96)])
    assert applied == 0 and any("not loaded" in p for p in problems)


async def test_a_rejection_keeps_the_act_unserved_and_a_disabled_reviewer_refuses(
    session: AsyncSession,
) -> None:
    await reviewer(session)
    await drafts(session, [94])

    assert await review(session, [decision(94, outcome="rejected")]) == (1, [])
    assert (await act(session, 94)).verification_status is VerificationStatus.REJECTED
    assert (await service(session).acts()).acts == []


async def test_a_disabled_reviewer_refuses(session: AsyncSession) -> None:
    await reviewer(session, UserStatus.DISABLED)
    await drafts(session, [94])

    applied, problems = await review(session, [decision(94)])

    assert applied == 0 and any("not an active account" in p for p in problems)
