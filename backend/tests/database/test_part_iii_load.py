"""Loading Part III drafts, applying review decisions and the stage 12 checks, on a migrated
database — ADR 0012 (A1, A2, A4, A5; OA15–OA17), REQ-CNT-002/005/006/009, REQ-REV-002/005.

Each test runs in a transaction that is rolled back. The Articles are the
committed extraction, loaded unchanged. Reviewer accounts and decisions are
synthetic fixtures (``*@example.test``) — never the Content Reviewer's.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview, ContentSource
from app.db.models.enums import (
    ContentType,
    ReviewAction,
    SourceType,
    UserStatus,
    VerificationStatus,
)
from app.db.models.identity import User
from scripts.part_iii.artifact import read_artifact
from scripts.part_iii.checks import database_problems
from scripts.part_iii.ledger import LedgerEntry
from scripts.part_iii.load import LoadError, apply_load, find_source, plan_load
from scripts.part_iii.review import ReviewError, apply_reviews, plan_reviews
from scripts.part_iii.source import EXPECTED_SHA256, LICENCE_NOTE, SOURCE_ROW
from tests.database.factories import PLACEHOLDER_HASH

ARTIFACT = read_artifact()
NOW = datetime(2026, 10, 3, 12, 0, 0, tzinfo=UTC)
REVIEWER = "reviewer@example.test"


async def _load(session: AsyncSession) -> int:
    return await apply_load(session, ARTIFACT, await plan_load(session, ARTIFACT))


async def _rows(session: AsyncSession) -> dict[str, Article]:
    source = await find_source(session)
    assert source is not None
    result = await session.execute(select(Article).where(Article.source_id == source.id))
    return {row.number: row for row in result.scalars()}


async def _account(
    session: AsyncSession, email: str = REVIEWER, status: UserStatus = UserStatus.ACTIVE
) -> User:
    user = User(email=email, password_hash=PLACEHOLDER_HASH, status=status)
    session.add(user)
    await session.flush()
    return user


def _entry(number: str = "21A", **overrides: Any) -> LedgerEntry:
    article = ARTIFACT.by_number()[number]
    data: dict[str, Any] = {
        "article": number,
        "text_sha256": article.text_sha256,
        "source_sha256": EXPECTED_SHA256,
        "printed_pages": list(article.printed_pages),
        "reviewer_email": REVIEWER,
        "reviewed_at": "2026-10-03T10:00:00Z",
        "decision": "approved",
        "notes": "Fixture decision for a test.",
        "checks": {
            "matches_printed_text": True,
            "number_and_title_correct": True,
            "nothing_added_or_left_out": True,
        },
    }
    return LedgerEntry.model_validate({**data, **overrides})


async def _reviews(session: AsyncSession, article_id: Any) -> list[ContentReview]:
    result = await session.execute(
        select(ContentReview)
        .where(ContentReview.content_id == article_id)
        .order_by(ContentReview.action)
    )
    return list(result.scalars())


# ------------------------------------------------------------------------ loading


async def test_the_source_row_is_created_with_the_approved_values(session: AsyncSession) -> None:
    await _load(session)

    source = await find_source(session)
    assert source is not None
    assert source.source_type is SourceType.CONSTITUTION
    assert {name: getattr(source, name) for name in SOURCE_ROW} == SOURCE_ROW
    assert source.checksum == f"sha256:{EXPECTED_SHA256}"
    assert source.licence_note == LICENCE_NOTE
    assert source.retrieved_at is None


async def test_the_30_articles_load_as_unchanged_drafts(session: AsyncSession) -> None:
    assert await _load(session) == 30

    rows = await _rows(session)
    assert set(rows) == set(ARTIFACT.by_number())
    for number, article in ARTIFACT.by_number().items():
        row = rows[number]
        assert row.official_text == article.official_text  # byte for byte: nothing normalised
        assert hashlib.sha256(row.official_text.encode("utf-8")).hexdigest() == article.text_sha256
        assert (row.title, row.part, row.chapter) == (article.title, "III", None)
        assert row.verification_status is VerificationStatus.DRAFT  # never verified by loading
        assert (row.reviewer_id, row.reviewed_at) == (None, None)
        assert (row.simplified_explanation, row.key_points) == (None, None)
    assert await session.scalar(select(func.count()).select_from(ContentReview)) == 0


async def test_loading_again_changes_nothing(session: AsyncSession) -> None:
    await _load(session)

    plan = await plan_load(session, ARTIFACT)
    inserted = await apply_load(session, ARTIFACT, plan)

    assert (plan.inserts, len(plan.unchanged), plan.conflicts, inserted) == ((), 30, (), 0)
    assert (
        await session.scalar(
            select(func.count())
            .select_from(ContentSource)
            .where(ContentSource.document == SOURCE_ROW["document"])
        )
        == 1
    )


async def test_a_partly_loaded_source_gets_only_the_missing_drafts(session: AsyncSession) -> None:
    await _load(session)
    rows = await _rows(session)
    await session.delete(rows["35"])
    await session.flush()

    plan = await plan_load(session, ARTIFACT)

    assert (plan.inserts, len(plan.unchanged)) == (("35",), 29)
    assert await apply_load(session, ARTIFACT, plan) == 1


async def test_a_verified_row_is_never_overwritten(session: AsyncSession) -> None:
    await _load(session)
    reviewer = await _account(session)
    await session.execute(
        update(Article)
        .where(Article.number == "14")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer.id,
            reviewed_at=NOW,
            official_text="14. Fixture altered text.",
        )
    )

    plan = await plan_load(session, ARTIFACT)

    assert plan.conflicts == ("14 (verified)",)
    with pytest.raises(LoadError, match="conflicts"):
        await apply_load(session, ARTIFACT, plan)
    row = (await _rows(session))["14"]
    await session.refresh(row)
    assert (row.official_text, row.verification_status) == (
        "14. Fixture altered text.",
        VerificationStatus.VERIFIED,
    )


async def test_an_identical_verified_row_is_left_alone(session: AsyncSession) -> None:
    await _load(session)
    reviewer = await _account(session)
    await session.execute(
        update(Article)
        .where(Article.number == "14")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer.id,
            reviewed_at=NOW,
        )
    )

    plan = await plan_load(session, ARTIFACT)

    assert "14" in plan.unchanged and plan.ok
    assert await apply_load(session, ARTIFACT, plan) == 0


async def test_a_source_row_with_other_values_blocks_the_load(session: AsyncSession) -> None:
    session.add(
        ContentSource(
            source_type=SourceType.CONSTITUTION,
            **{**SOURCE_ROW, "licence_note": "Fixture: a different note."},
        )
    )
    await session.flush()

    plan = await plan_load(session, ARTIFACT)

    assert plan.source_conflicts == ("licence_note differs from the approved value",)
    with pytest.raises(LoadError):
        await apply_load(session, ARTIFACT, plan)
    assert (
        await session.scalar(select(func.count()).select_from(Article).where(Article.part == "III"))
        == 0
    )


# ----------------------------------------------------------------- the review ledger


async def test_an_approval_verifies_the_article_with_its_provenance(session: AsyncSession) -> None:
    await _load(session)
    reviewer = await _account(session)
    entry = _entry()

    plan = await plan_reviews(session, ARTIFACT, [entry], NOW)
    assert await apply_reviews(session, plan) == 1

    row = (await _rows(session))["21A"]
    await session.refresh(row)
    assert row.verification_status is VerificationStatus.VERIFIED
    assert (row.reviewer_id, row.reviewed_at) == (reviewer.id, entry.reviewed)
    submitted, approved = sorted(
        await _reviews(session, row.id), key=lambda r: r.action is ReviewAction.APPROVED
    )
    assert submitted.action is ReviewAction.SUBMITTED and approved.action is ReviewAction.APPROVED
    for review in (submitted, approved):
        assert (review.content_type, review.reviewer_id, review.created_at) == (
            ContentType.ARTICLE,
            reviewer.id,
            entry.reviewed,
        )
        assert entry.tag in (review.notes or "")
    assert approved.notes == (
        f"Fixture decision for a test.\n{entry.tag} text_sha256={entry.text_sha256} "
        f"source_sha256={EXPECTED_SHA256} printed_pages=11-11 reviewed_at=2026-10-03T10:00:00Z"
    )
    assert await database_problems(session, ARTIFACT) == []


async def test_applying_the_ledger_again_changes_nothing(session: AsyncSession) -> None:
    await _load(session)
    await _account(session)
    await apply_reviews(session, await plan_reviews(session, ARTIFACT, [_entry()], NOW))

    again = await plan_reviews(session, ARTIFACT, [_entry()], NOW)

    assert [decision.applied for decision in again.decisions] == [True]
    assert await apply_reviews(session, again) == 0
    row = (await _rows(session))["21A"]
    assert len(await _reviews(session, row.id)) == 2


async def test_a_rejection_records_the_reason_and_is_never_served(session: AsyncSession) -> None:
    await _load(session)
    await _account(session)
    rejection = _entry(decision="rejected", notes="Fixture: a word differs from the page.")

    await apply_reviews(session, await plan_reviews(session, ARTIFACT, [rejection], NOW))

    row = (await _rows(session))["21A"]
    await session.refresh(row)
    assert row.verification_status is VerificationStatus.REJECTED
    actions = {review.action for review in await _reviews(session, row.id)}
    assert actions == {ReviewAction.SUBMITTED, ReviewAction.REJECTED}


@pytest.mark.parametrize(
    ("setup", "problem"),
    [
        ("no-account", "reviewer account does not exist or is not active"),
        ("disabled-account", "reviewer account does not exist or is not active"),
        ("stale-stored-text", "stale: the stored text is not the reviewed text"),
        ("not-loaded", "the Article is not loaded"),
    ],
)
async def test_decisions_that_cannot_stand_are_refused(
    session: AsyncSession, setup: str, problem: str
) -> None:
    if setup != "not-loaded":
        await _load(session)
    if setup != "no-account":
        await _account(
            session,
            status=UserStatus.DISABLED if setup == "disabled-account" else UserStatus.ACTIVE,
        )
    if setup == "stale-stored-text":
        await session.execute(
            update(Article)
            .where(Article.number == "21A")
            .values(official_text="[^1][21A. Fixture altered.]\n---\n[^1]: Fixture.")
        )

    plan = await plan_reviews(session, ARTIFACT, [_entry()], NOW)

    assert any(problem in found for found in plan.problems), plan.problems
    with pytest.raises(ReviewError):
        await apply_reviews(session, plan)


async def test_one_bad_decision_applies_none(session: AsyncSession) -> None:
    await _load(session)
    await _account(session)
    good, stale = _entry("12"), _entry("21A", text_sha256="c" * 64)

    plan = await plan_reviews(session, ARTIFACT, [good, stale], NOW)

    with pytest.raises(ReviewError):
        await apply_reviews(session, plan)
    rows = await _rows(session)
    assert {rows[n].verification_status for n in ("12", "21A")} == {VerificationStatus.DRAFT}


async def test_a_verified_article_is_never_decided_again(session: AsyncSession) -> None:
    await _load(session)
    await _account(session)
    await apply_reviews(session, await plan_reviews(session, ARTIFACT, [_entry()], NOW))

    later = await plan_reviews(
        session, ARTIFACT, [_entry(decision="rejected", notes="Fixture: later.")], NOW
    )

    assert later.problems == ["entry 1 (Article 21A): the Article is already verified"]


async def test_a_rejection_then_an_approval_in_order(session: AsyncSession) -> None:
    await _load(session)
    await _account(session)
    entries = [
        _entry(
            decision="rejected", notes="Fixture: first look.", reviewed_at="2026-10-03T09:00:00Z"
        ),
        _entry(reviewed_at="2026-10-03T11:00:00Z"),
    ]

    assert await apply_reviews(session, await plan_reviews(session, ARTIFACT, entries, NOW)) == 2

    row = (await _rows(session))["21A"]
    await session.refresh(row)
    assert row.verification_status is VerificationStatus.VERIFIED
    assert len(await _reviews(session, row.id)) == 4


# ---------------------------------------------------------------- stage 12 checks


async def test_the_checks_pass_on_a_fresh_load_and_flag_a_bare_verification(
    session: AsyncSession,
) -> None:
    assert await database_problems(session, ARTIFACT) == ["the Part III source row is not loaded"]
    await _load(session)
    assert await database_problems(session, ARTIFACT) == []

    reviewer = await _account(session)
    await session.execute(
        update(Article)
        .where(Article.number == "12")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer.id,
            reviewed_at=NOW,
        )
    )
    await session.execute(
        update(Article)
        .where(Article.number == "13")
        .values(verification_status=VerificationStatus.VERIFIED)
    )
    await session.execute(
        update(Article)
        .where(Article.number == "14")
        .values(simplified_explanation="Fixture explanation.")
    )

    assert await database_problems(session, ARTIFACT) == [
        "Article 12: verified without an approval bound to its text (OA17)",
        "Article 13: verified without a reviewer and a review time (REQ-CNT-009)",
        "Article 14: differs from its extracted record",
    ]
