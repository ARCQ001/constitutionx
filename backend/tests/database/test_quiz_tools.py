"""Quiz candidates on a migrated database: draft loading, owner review and publication —
ADR 0014 (content-write convention), REQ-QZ-001/004, REQ-CNT-006/009, REQ-REV-002–005.

Most tests run in one transaction that is rolled back (the ``session`` fixture). The
coordination test needs two connections, so it commits its setup and removes every row it
made, in foreign-key order, before it ends. Part III is loaded by its own loader and its
Articles are then verified directly, as the Learn tests set up state. Reviewer accounts and
decisions are synthetic (``*@example.test``) — never the Content Reviewer's.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.models.content import Article, ContentReview, ContentSource
from app.db.models.enums import (
    ContentType,
    QuizStatus,
    ReviewAction,
    UserStatus,
    VerificationStatus,
)
from app.db.models.identity import User
from app.db.models.quiz import Question, Quiz
from app.repositories.quiz_repo import QuizRepository
from scripts.quiz.candidates import CandidateSet
from scripts.quiz.ledger import QuestionDecision, QuizDecision
from scripts.quiz.load import (
    QuizLoadError,
    apply_quiz_load,
    plan_quiz_load,
    read_quiz_snapshot,
)
from scripts.quiz.review import (
    QuizReviewError,
    apply_quiz_reviews,
    plan_quiz_reviews,
    read_review_snapshot,
)
from tests.database.factories import PLACEHOLDER_HASH
from tests.database.test_learn_load import PART_III, load_part_iii
from tests.unit.quiz_builders import (
    CANDIDATES,
    NOW,
    REVIEWER,
    candidate_set,
    publish_quiz_1,
    question,
    raw_records,
    write_records,
)

Entries = Sequence[QuestionDecision | QuizDecision]


async def load(session: AsyncSession, candidates: CandidateSet = CANDIDATES) -> tuple[int, int]:
    session.expire_all()
    snapshot = await read_quiz_snapshot(session, PART_III, candidates, lock=True)
    return await apply_quiz_load(
        session, candidates, snapshot, plan_quiz_load(snapshot, candidates)
    )


async def counts(session: AsyncSession) -> tuple[int, int, int]:
    """(quizzes, questions, question/quiz review rows)."""
    quizzes = await session.scalar(select(func.count()).select_from(Quiz))
    questions = await session.scalar(select(func.count()).select_from(Question))
    reviews = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(ContentReview.content_type.in_([ContentType.QUESTION, ContentType.QUIZ]))
    )
    return int(quizzes or 0), int(questions or 0), int(reviews or 0)


async def reviewer(session: AsyncSession, status: UserStatus = UserStatus.ACTIVE) -> uuid.UUID:
    user = User(email=REVIEWER, password_hash=PLACEHOLDER_HASH, status=status)
    session.add(user)
    await session.flush()
    return user.id


async def verify_articles(session: AsyncSession, reviewer_id: uuid.UUID) -> None:
    await session.execute(
        update(Article)
        .where(Article.part == "III")
        .values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer_id,
            reviewed_at=datetime(2026, 10, 4, 9, 0, 0, tzinfo=UTC),
        )
    )


async def ready(session: AsyncSession) -> uuid.UUID:
    """Part III loaded and verified, the candidates loaded, one active reviewer."""
    await load_part_iii(session)
    reviewer_id = await reviewer(session)
    await verify_articles(session, reviewer_id)
    await load(session)
    return reviewer_id


async def apply(session: AsyncSession, entries: Entries) -> int:
    session.expire_all()
    emails = [entry.reviewer_email for entry in entries]
    snap = await read_review_snapshot(session, PART_III, CANDIDATES, emails, lock=True)
    return await apply_quiz_reviews(session, plan_quiz_reviews(snap, CANDIDATES, entries, NOW))


# ------------------------------------------------------------------- draft loading


async def test_candidates_load_as_drafts_once(session: AsyncSession) -> None:
    await load_part_iii(session)
    assert await load(session) == (5, 10)
    assert await counts(session) == (5, 10, 0)
    quizzes = (await session.execute(select(Quiz))).scalars().all()
    assert {q.status for q in quizzes} == {QuizStatus.DRAFT}
    questions = (await session.execute(select(Question))).scalars().all()
    assert {q.verification_status for q in questions} == {VerificationStatus.DRAFT}
    assert all(q.reviewer_id is None and q.reviewed_at is None for q in questions)
    assert await QuizRepository(session).count() == 0  # nothing is served
    assert await load(session) == (0, 0)  # idempotent
    assert await counts(session) == (5, 10, 0)


async def test_a_question_added_to_a_draft_quiz_updates_the_quiz_row(
    session: AsyncSession, tmp_path: Path
) -> None:
    await load_part_iii(session)
    first = candidate_set(write_records(tmp_path / "one.jsonl", raw_records()[:1]))
    assert await load(session, first) == (1, 1)
    before = await session.scalar(select(Quiz.updated_at))
    assert before is not None
    assert await load(session) == (4, 9)
    session.expire_all()
    quiz_1 = await session.execute(select(Quiz).where(Quiz.title == first.quizzes()[0].title))
    assert quiz_1.scalar_one().updated_at > before  # ADR 0014: membership change touches it


async def test_a_conflict_writes_nothing(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load(session)
    await session.execute(update(Question).values(explanation="Changed directly."))
    await session.execute(
        delete(Question).where(Question.prompt == CANDIDATES.candidates[2].prompt)
    )
    snapshot = await read_quiz_snapshot(session, PART_III, CANDIDATES, lock=True)
    plan = plan_quiz_load(snapshot, CANDIDATES)
    assert not plan.ok and plan.question_inserts == 0
    with pytest.raises(QuizLoadError):
        await apply_quiz_load(session, CANDIDATES, snapshot, plan)
    assert await counts(session) == (5, 9, 0)


# ------------------------------------------------------------------- review and publication


async def test_approving_then_publishing_serves_the_quiz_with_audit_rows(
    session: AsyncSession,
) -> None:
    reviewer_id = await ready(session)
    assert await apply(session, publish_quiz_1()) == 3
    title = CANDIDATES.quizzes()[0].title
    quiz = (await session.execute(select(Quiz).where(Quiz.title == title))).scalar_one()
    assert quiz.status is QuizStatus.PUBLISHED
    questions = (
        await session.execute(select(Question).where(Question.quiz_id == quiz.id))
    ).scalars()
    assert {(q.verification_status, q.reviewer_id) for q in questions} == {
        (VerificationStatus.VERIFIED, reviewer_id)
    }
    rows = (await session.execute(select(ContentReview).order_by(ContentReview.id))).scalars().all()
    assert sorted((r.content_type, r.action) for r in rows) == sorted(
        [
            (ContentType.QUESTION, ReviewAction.SUBMITTED),
            (ContentType.QUESTION, ReviewAction.APPROVED),
        ]
        * 2
        + [(ContentType.QUIZ, ReviewAction.SUBMITTED), (ContentType.QUIZ, ReviewAction.APPROVED)]
    )
    assert all("[quiz-ledger:" in (r.notes or "") for r in rows)
    assert await QuizRepository(session).count() == 1  # only the published quiz is served
    assert await apply(session, publish_quiz_1()) == 0  # applying again writes nothing


async def _refused(session: AsyncSession, entries: Entries, reason: str) -> None:
    before = await counts(session)
    with pytest.raises(QuizReviewError, match=reason):
        await apply(session, entries)
    assert await counts(session) == before


async def test_a_stale_decision_applies_nothing(session: AsyncSession) -> None:
    await ready(session)
    await _refused(
        session,
        [question("demo-quiz-1-q1", review_sha256="0" * 64), question("demo-quiz-1-q2")],
        "stale",
    )


async def test_an_inactive_or_unknown_reviewer_applies_nothing(session: AsyncSession) -> None:
    await load_part_iii(session)
    reviewer_id = await reviewer(session, UserStatus.DISABLED)
    await verify_articles(session, reviewer_id)
    await load(session)
    await _refused(session, publish_quiz_1(), "not active")
    other = [question("demo-quiz-1-q1", reviewer_email="nobody@example.test")]
    await _refused(session, other, "does not exist")


async def test_one_unverified_article_applies_no_decision_at_all(session: AsyncSession) -> None:
    await ready(session)
    await session.execute(
        update(Article)
        .where(Article.number == "14")
        .values(verification_status=VerificationStatus.DRAFT, reviewer_id=None, reviewed_at=None)
    )
    entries = [question("demo-quiz-2-q1"), question("demo-quiz-2-q2"), *publish_quiz_1()]
    await _refused(session, entries, "Article 14 is not verified")
    statuses = (await session.execute(select(Question.verification_status))).scalars().all()
    assert set(statuses) == {VerificationStatus.DRAFT}  # quiz 2 was not verified either


async def test_a_quiz_left_with_a_rejected_question_is_never_published(
    session: AsyncSession,
) -> None:
    await ready(session)
    entries = [question("demo-quiz-1-q1"), question("demo-quiz-1-q2", decision="rejected")]
    assert await apply(session, entries) == 2
    statuses = set((await session.execute(select(Quiz.status))).scalars().all())
    assert statuses == {QuizStatus.DRAFT}
    assert await QuizRepository(session).count() == 0


# ------------------------------------------------------------------- versus attempt grading


async def _remove_committed(url: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(delete(ContentReview))
            await connection.execute(delete(Question))
            await connection.execute(delete(Quiz))
            await connection.execute(delete(Article))
            await connection.execute(delete(ContentSource))
            await connection.execute(delete(User).where(User.email == REVIEWER))
    finally:
        await engine.dispose()


async def test_a_content_writer_waits_for_an_attempt_grading_the_quiz(
    migrated_url: SecretStr,
) -> None:
    """Grading holds the served quiz ``FOR SHARE`` to its commit; a write run's snapshot takes
    the same quiz ``FOR UPDATE`` (after the source row), so it cannot proceed until the
    attempt ends — the coordination ADR 0014 requires of every content writer."""
    url = migrated_url.get_secret_value()
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as setup, setup.begin():
            await ready(setup)
            await apply(setup, publish_quiz_1())
            quiz_id = await setup.scalar(select(Quiz.id).where(Quiz.status == QuizStatus.PUBLISHED))
        assert quiz_id is not None
        async with AsyncSession(engine) as grading, grading.begin():
            assert await QuizRepository(grading).find(quiz_id, share_lock=True) is not None
            with pytest.raises(DBAPIError) as blocked:
                async with AsyncSession(engine) as writer, writer.begin():
                    await writer.execute(text("SET LOCAL lock_timeout = '300ms'"))
                    await read_quiz_snapshot(writer, PART_III, CANDIDATES, lock=True)
            # lock_not_available: the writer waited on the attempt's lock, not some other error
            assert getattr(blocked.value.orig, "sqlstate", None) == "55P03"
        async with AsyncSession(engine) as writer, writer.begin():  # the attempt has ended
            await writer.execute(text("SET LOCAL lock_timeout = '2s'"))
            snapshot = await read_quiz_snapshot(writer, PART_III, CANDIDATES, lock=True)
            assert plan_quiz_load(snapshot, CANDIDATES).question_inserts == 0
    finally:
        await engine.dispose()
        await _remove_committed(url)
