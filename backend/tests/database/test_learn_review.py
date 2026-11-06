"""Applying Learn module reviews and validating them, on a migrated database — ADR 0013 (A9,
A10; addendum R2, R3, R6, R7), REQ-CNT-002/006/009, REQ-REV-002/005.

Each test runs in a transaction that is rolled back. Part III and the modules are loaded by
their own loaders; linked Articles are then verified directly, as the Part III tests set up
state. Reviewer accounts and decisions are synthetic fixtures (``*@example.test``) — never the
Content Reviewer's.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentRelation, ContentReview, LearningModule
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.part_iii.learn_checks import learn_database_problems
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_review import (
    LearnReviewError,
    LearnReviewPlan,
    apply_learn_reviews,
    plan_learn_reviews,
    read_review_snapshot,
)
from tests.database.factories import PLACEHOLDER_HASH
from tests.database.test_learn_load import (
    LEARN,
    PART_III,
    article_ids,
    counts,
    load_modules,
    load_part_iii,
    module_ids,
)

NOW = datetime(2026, 10, 11, 12, 0, 0, tzinfo=UTC)
REVIEWER = "reviewer@example.test"
ALL_CHECKED = dict.fromkeys(
    (
        "title_matches_printed_heading",
        "order_matches_print",
        "articles_match_printed_list",
        "source_and_empty_text_confirmed",
    ),
    True,
)


def decision(order: int = 7, **overrides: Any) -> LearnLedgerEntry:
    module = LEARN.by_order()[order]
    fields: dict[str, Any] = {
        "order_index": order,
        "title": module.title,
        "review_sha256": module.review_sha256,
        "source_sha256": LEARN.source_sha256,
        "reviewer_email": REVIEWER,
        "reviewed_at": "2026-10-11T09:00:00Z",
        "decision": "approved",
        "notes": "Synthetic fixture: compared with the printed page.",
        "checks": dict(ALL_CHECKED),
    }
    return LearnLedgerEntry.model_validate({**fields, **overrides})


def rejection(order: int = 7, **overrides: Any) -> LearnLedgerEntry:
    fields = {
        "decision": "rejected",
        "reviewed_at": "2026-10-11T08:00:00Z",
        "checks": dict(ALL_CHECKED) | {"articles_match_printed_list": False},
    }
    return decision(order, **(fields | overrides))


async def account(
    session: AsyncSession, email: str = REVIEWER, status: UserStatus = UserStatus.ACTIVE
) -> User:
    user = User(email=email, password_hash=PLACEHOLDER_HASH, status=status)
    session.add(user)
    await session.flush()
    return user


async def ready(session: AsyncSession) -> uuid.UUID:
    """Part III and the modules loaded; every Part III Article verified; one active reviewer.

    Returns the reviewer's id, read before anything is expired: the helpers below expire
    the session to read the database afresh, and an expired object cannot be lazily
    reloaded in an async session."""
    await load_part_iii(session)
    await load_modules(session)
    reviewer = await account(session)
    reviewer_id = reviewer.id
    await session.execute(
        update(Article)
        .where(Article.part == "III")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer.id,
            reviewed_at=datetime(2026, 10, 4, 9, 0, 0, tzinfo=UTC),
        )
    )
    return reviewer_id


async def review_plan(
    session: AsyncSession, entries: list[LearnLedgerEntry], *, lock: bool = True
) -> LearnReviewPlan:
    session.expire_all()  # read what the database holds, not what the session remembers
    emails = [entry.reviewer_email for entry in entries]
    snapshot = await read_review_snapshot(session, PART_III, emails, lock=lock)
    return plan_learn_reviews(snapshot, LEARN, entries, NOW)


async def apply(session: AsyncSession, entries: list[LearnLedgerEntry]) -> int:
    plan = await review_plan(session, entries)
    assert plan.problems == []
    return await apply_learn_reviews(session, plan)


async def module(session: AsyncSession, order: int) -> LearningModule:
    session.expire_all()
    found = await session.scalar(select(LearningModule).where(LearningModule.order_index == order))
    assert found is not None
    return found


async def module_reviews(session: AsyncSession, order: int) -> list[ContentReview]:
    module_id = (await module_ids(session))[order]
    rows = await session.execute(
        select(ContentReview)
        .where(
            ContentReview.content_type == ContentType.LEARNING_MODULE,
            ContentReview.content_id == module_id,
        )
        .order_by(ContentReview.created_at, ContentReview.action)
    )
    return list(rows.scalars())


async def problems(session: AsyncSession, entries: list[LearnLedgerEntry]) -> list[str]:
    """The validator over a real, read-only snapshot (no lock)."""
    session.expire_all()
    emails = [entry.reviewer_email for entry in entries]
    snapshot = await read_review_snapshot(session, PART_III, emails, lock=False)
    return learn_database_problems(snapshot, LEARN, entries, NOW)


# ------------------------------------------------------------------- applying decisions


async def test_an_approval_writes_two_rows_and_verifies_only_its_module(
    session: AsyncSession,
) -> None:
    reviewer = await ready(session)
    approval = decision(7)

    assert await apply(session, [approval]) == 1

    seventh = await module(session, 7)
    assert seventh.verification_status is VerificationStatus.VERIFIED
    assert (seventh.reviewer_id, seventh.reviewed_at) == (reviewer, approval.reviewed)
    rows = await module_reviews(session, 7)
    assert sorted(str(row.action) for row in rows) == ["approved", "submitted"]  # same time
    assert all(approval.tag in str(row.notes) for row in rows)
    assert all(row.reviewer_id == reviewer and row.created_at == approval.reviewed for row in rows)
    assert any(f"review_sha256={approval.review_sha256}" in str(row.notes) for row in rows)
    for order in (1, 2, 3, 4, 5, 6, 8):
        assert (await module(session, order)).verification_status is VerificationStatus.DRAFT


async def test_a_rejection_never_verifies(session: AsyncSession) -> None:
    await ready(session)

    assert await apply(session, [rejection(7)]) == 1

    assert (await module(session, 7)).verification_status is VerificationStatus.REJECTED
    assert [r.action for r in await module_reviews(session, 7)].count(ReviewAction.REJECTED) == 1


async def test_a_rejection_then_a_later_approval(session: AsyncSession) -> None:
    await ready(session)

    assert await apply(session, [rejection(7), decision(7)]) == 2

    assert (await module(session, 7)).verification_status is VerificationStatus.VERIFIED
    assert len(await module_reviews(session, 7)) == 4


async def test_applying_again_writes_nothing(session: AsyncSession) -> None:
    await ready(session)
    ledger = [rejection(7), decision(7), decision(1)]
    assert await apply(session, ledger) == 3
    before = await counts(session)

    again = await review_plan(session, ledger)

    assert again.problems == [] and again.pending == []
    assert [d.applied for d in again.decisions] == [True, True, True]
    assert await apply_learn_reviews(session, again) == 0
    assert await counts(session) == before == (8, 27, 6)


async def test_the_reviewer_email_is_matched_case_insensitively(session: AsyncSession) -> None:
    """``user.email`` is CITEXT: the ledger's capitalisation finds the same account."""
    reviewer = await ready(session)

    assert await apply(session, [decision(7, reviewer_email="Reviewer@Example.Test")]) == 1
    assert (await module(session, 7)).reviewer_id == reviewer


async def test_the_source_row_lock_is_taken_and_a_read_only_plan_takes_none(
    session: AsyncSession,
) -> None:
    await ready(session)

    assert (await review_plan(session, [decision(7)], lock=True)).problems == []
    assert (await review_plan(session, [decision(7)], lock=False)).problems == []


# ------------------------------------------------------------------- refused, all or nothing


async def _refused(session: AsyncSession, entries: list[LearnLedgerEntry], message: str) -> None:
    before = await counts(session)
    refused = await review_plan(session, entries)

    assert any(message in problem for problem in refused.problems), refused.problems
    assert refused.decisions == []
    with pytest.raises(LearnReviewError):
        await apply_learn_reviews(session, refused)
    assert await counts(session) == before


async def test_a_stale_fingerprint_is_refused(session: AsyncSession) -> None:
    await ready(session)

    await _refused(session, [decision(7, review_sha256="0" * 64)], "stale")


async def test_one_bad_decision_applies_none(session: AsyncSession) -> None:
    await ready(session)

    await _refused(session, [decision(1), decision(7, review_sha256="0" * 64)], "stale")
    assert (await module(session, 1)).verification_status is VerificationStatus.DRAFT


async def test_an_approval_with_an_unverified_linked_article_is_refused(
    session: AsyncSession,
) -> None:
    """R2, against real Article rows; a rejection needs nothing of them."""
    await ready(session)
    await session.execute(
        update(Article)
        .where(Article.number == "31B")
        .values(verification_status=VerificationStatus.DRAFT, reviewer_id=None, reviewed_at=None)
    )

    await _refused(session, [decision(7)], "Article 31B is not verified and unsuperseded (R2)")
    assert await apply(session, [rejection(7)]) == 1


async def test_a_reviewer_without_an_account_is_refused(session: AsyncSession) -> None:
    await ready(session)

    await _refused(
        session,
        [decision(7, reviewer_email="nobody@example.test")],
        "the reviewer account does not exist or is not active",
    )


async def test_a_pending_decision_by_an_inactive_reviewer_is_refused(session: AsyncSession) -> None:
    reviewer = await ready(session)
    await session.execute(
        update(User).where(User.id == reviewer).values(status=UserStatus.DISABLED)
    )

    await _refused(session, [decision(7)], "the reviewer account does not exist or is not active")


async def test_an_applied_decision_survives_its_reviewer_becoming_inactive(
    session: AsyncSession,
) -> None:
    reviewer = await ready(session)
    approval = decision(7)
    await apply(session, [approval])
    await session.execute(
        update(User).where(User.id == reviewer).values(status=UserStatus.DISABLED)
    )

    still = await review_plan(session, [approval])
    assert still.problems == [] and still.pending == []

    await _refused(
        session, [approval, decision(1)], "line 2 (module 1): the reviewer account does not exist"
    )


async def test_a_tag_whose_module_was_reverted_is_refused(session: AsyncSession) -> None:
    await ready(session)
    approval = decision(7)
    await apply(session, [approval])
    await session.execute(
        update(LearningModule)
        .where(LearningModule.order_index == 7)
        .values(verification_status=VerificationStatus.DRAFT, reviewer_id=None, reviewed_at=None)
    )

    await _refused(session, [approval], "module 7: its stored status, reviewer or review time")


async def test_a_tag_on_an_extra_row_is_refused(session: AsyncSession) -> None:
    reviewer = await ready(session)
    approval = decision(7)
    await apply(session, [approval])
    session.add(
        ContentReview(
            content_type=ContentType.LEARNING_MODULE,
            content_id=(await module_ids(session))[7],
            reviewer_id=reviewer,
            action=ReviewAction.APPROVED,
            notes=f"A duplicated decision row {approval.tag}",
            created_at=approval.reviewed,
        )
    )
    await session.flush()

    await _refused(session, [approval], "its tag is on review rows that are not this decision's")


# ------------------------------------------------------------------- the validator, read-only


async def test_the_validator_passes_a_fresh_load_and_pending_decisions(
    session: AsyncSession,
) -> None:
    await ready(session)

    assert await problems(session, []) == []
    assert await problems(session, [decision(order) for order in range(1, 9)]) == []


async def test_the_validator_passes_applied_decisions(session: AsyncSession) -> None:
    await ready(session)
    ledger = [rejection(7), decision(7), decision(1)]
    await apply(session, ledger)

    assert await problems(session, ledger) == []


async def test_the_validator_flags_a_review_the_ledger_does_not_explain(
    session: AsyncSession,
) -> None:
    reviewer = await ready(session)
    await session.execute(
        update(LearningModule)
        .where(LearningModule.order_index == 3)
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer,
            reviewed_at=NOW,
        )
    )

    assert await problems(session, []) == [
        "module 3: its stored status, reviewer or review time is not what its applied "
        "decisions leave (stored verified, expected draft)"
    ]


async def test_the_validator_enforces_r3(session: AsyncSession) -> None:
    await ready(session)
    approval = decision(7)
    await apply(session, [approval])
    await session.execute(
        update(Article)
        .where(Article.number == "31B")
        .values(verification_status=VerificationStatus.DRAFT, reviewer_id=None, reviewed_at=None)
    )

    assert await problems(session, [approval]) == [
        "module 7: verified, but Article 31B is not verified and unsuperseded (R3)"
    ]


async def test_the_validator_flags_a_relation_removed_directly(session: AsyncSession) -> None:
    await ready(session)
    await session.execute(
        delete(ContentRelation).where(
            ContentRelation.from_id == (await module_ids(session))[2],
            ContentRelation.to_id == (await article_ids(session))["14"],
        )
    )

    assert "load: module 2: its relations are not the committed Articles" in await problems(
        session, []
    )


async def test_validating_writes_nothing(session: AsyncSession) -> None:
    await ready(session)
    ledger = [decision(7)]
    await apply(session, ledger)
    before = await counts(session)
    statuses = [(await module(session, order)).verification_status for order in range(1, 9)]

    assert await problems(session, ledger) == []
    assert await counts(session) == before
    assert [(await module(session, order)).verification_status for order in range(1, 9)] == statuses
