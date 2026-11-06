"""Learn lesson delivery on a migrated database — ADR 0013, REQ-CNT-005/006/009, REQ-REV-002–005.

Every test runs in one transaction that is rolled back (the ``session`` fixture). Part III and
the eight module records are loaded by their own loaders. The lesson is the committed draft;
reviewer accounts and decisions are synthetic (``*@example.test``) — never the Content
Reviewer's, and never written to the committed ledger.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentReview, LearningModule
from app.db.models.enums import ContentType, VerificationStatus
from scripts.learn_lesson.candidates import LessonSet, read_lessons
from scripts.learn_lesson.ledger import Checks, LessonDecision
from scripts.learn_lesson.store import apply_delivery, plan_delivery, read_source
from scripts.part_iii.source import EXPECTED_SHA256
from tests.database.test_learn_load import PART_III, load_modules, load_part_iii, plan
from tests.database.test_quiz_tools import reviewer, verify_articles

LESSONS: LessonSet = read_lessons(PART_III)
KEY = "lesson-right-to-freedom"
NOW = datetime(2026, 10, 19, 12, 0, 0, tzinfo=UTC)
ALL_TRUE = Checks(
    paraphrase_accurate_to_cited_clauses=True,
    who_is_protected_stated_correctly=True,
    quotes_citations_and_pages_correct=True,
    plain_neutral_and_not_legal_advice=True,
    meets_the_objective=True,
)


def decision(outcome: str = "approved", **changes: object) -> LessonDecision:
    values: dict[str, object] = {
        "lesson_key": KEY,
        "review_sha256": LESSONS.by_key()[KEY].review_sha256,
        "source_sha256": EXPECTED_SHA256,
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-10-19T10:00:00Z",
        "decision": outcome,
        "checks": ALL_TRUE,
        "notes": "Synthetic test decision.",
        **changes,
    }
    return LessonDecision.model_validate(values)


async def deliver(session: AsyncSession, entries: list[LessonDecision]) -> tuple[int, list[str]]:
    session.expire_all()
    source = await read_source(session, lock=True)
    assert source is not None
    planned = await plan_delivery(session, LESSONS, entries, source, NOW)
    if planned.problems:
        return 0, planned.problems
    return await apply_delivery(session, LESSONS, source, planned), []


async def module(session: AsyncSession) -> LearningModule:
    row = await session.scalar(select(LearningModule).where(LearningModule.order_index == 3))
    assert row is not None
    return row


async def ready(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    await verify_articles(session, await reviewer(session))


async def test_an_approved_lesson_fills_only_the_body_and_keeps_the_grouping_review(
    session: AsyncSession,
) -> None:
    await ready(session)

    assert await deliver(session, [decision()]) == (1, [])

    row = await module(session)
    lesson = LESSONS.by_key()[KEY].lesson
    assert (row.objective, row.body) == (lesson.objective, lesson.rendered_body())
    assert row.verification_status == VerificationStatus.DRAFT  # the grouping is not approved
    assert row.reviewer_id is None
    tags = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(ContentReview.content_type == ContentType.LEARNING_MODULE)
    )
    assert tags == 2  # submitted + approved, tagged [lesson-ledger:…]
    assert await deliver(session, [decision()]) == (0, [])  # already applied


async def test_the_module_loader_still_sees_a_delivered_module_as_unchanged(
    session: AsyncSession,
) -> None:
    await ready(session)
    await deliver(session, [decision()])

    planned = await plan(session, lock=False)

    assert planned.conflicts == () and 3 in planned.unchanged


async def test_other_text_in_the_module_is_a_conflict_never_overwritten(
    session: AsyncSession,
) -> None:
    await ready(session)
    row = await module(session)
    row.body = "Someone else's text."
    await session.flush()

    applied, problems = await deliver(session, [decision()])

    assert applied == 0 and any("other text" in p for p in problems)
    assert (await module(session)).body == "Someone else's text."
    assert (await plan(session, lock=False)).conflicts  # and the module loader agrees


async def test_rejection_changes_nothing_but_the_history(session: AsyncSession) -> None:
    await ready(session)

    assert (await deliver(session, [decision("rejected")]))[0] == 1

    row = await module(session)
    assert (row.objective, row.body) == (None, None)


async def test_problems_refuse_every_decision(session: AsyncSession) -> None:
    await ready(session)
    unchecked = decision(checks=ALL_TRUE.model_copy(update={"meets_the_objective": False}))
    stale = decision(review_sha256="0" * 64)
    unknown_reviewer = decision(reviewer_email="nobody@example.test")

    for entry in (unchecked, stale, unknown_reviewer):
        applied, problems = await deliver(session, [entry])
        assert applied == 0 and problems
    assert (await module(session)).body is None


async def test_unverified_articles_refuse_the_approval(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    await reviewer(session)

    _, problems = await deliver(session, [decision()])

    assert any("not verified" in p for p in problems)
