"""Quiz data access — §10.7, §22, REQ-QZ-001, REQ-QZ-005, REQ-PERF-004.

Database access only: no HTTP errors and no envelopes. Every read sees only **served**
rows:

- a question is served when it is ``verified`` and of a gradable type
  (``app/domain/quiz/scoring.py``);
- a quiz is served when it is ``published``, has at least one served question, and has
  no ``verified`` question of a type that cannot be graded yet. Serving the rest of such
  a quiz would change the quiz its reviewers approved, so none of it is served.

``correct_answer`` and ``explanation`` are read only by ``keyed_questions``, for grading
and for the snapshot each answer stores (spec v3.4); the question rows served before
submission (``questions``) never select them (REQ-QZ-001). A submitted attempt's result
is rebuilt from its own ``answer`` rows (``answers``), never from current questions.

**Grading snapshot.** ``find(share_lock=True)`` and ``keyed_questions`` hold the quiz and
its served questions ``FOR SHARE`` to the commit: no graded question can be updated or
deleted, and the quiz cannot be unpublished, until the attempt commits. A row lock
cannot stop a *new* question being inserted, so ``served_membership`` re-reads the
served set under the account lock just before the attempt is written; a change makes
the submission stale (409). An insert committing after that read yields a newer
version, never an attempt graded against a set other than the one it records.

A page costs two statements whatever its size (a count; the page with each quiz's
question count as a correlated subquery). A detail costs two whatever its question
count: the quiz with its optional source, then its served questions. Questions sort by
``created_at``, then ``id``: §10.7 gives them no order column.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Row, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentSource
from app.db.models.enums import QuestionType, QuizStatus, VerificationStatus
from app.db.models.quiz import Answer, Question, Quiz, QuizAttempt
from app.domain.quiz.scoring import GRADABLE_TYPES
from app.schemas.jsonb.quiz import CorrectAnswer, GivenAnswer, QuestionOptions


@dataclass(frozen=True, slots=True)
class StoredAnswer:
    """What an ``answer`` row keeps of one graded question (spec v3.4)."""

    question_id: uuid.UUID
    given_answer: GivenAnswer
    is_correct: bool
    correct_answer: CorrectAnswer
    explanation: str


#: One list row: id, title, topic, difficulty, question_count.
ListRow = Row[tuple[uuid.UUID, str | None, str | None, str | None, int]]
#: One question as served: id, type, prompt, options, difficulty, updated_at.
QuestionRow = Row[
    tuple[uuid.UUID, QuestionType | None, str | None, QuestionOptions | None, str | None, datetime]
]


def _served_question() -> ColumnElement[bool]:
    return (
        Question.verification_status == VerificationStatus.VERIFIED
    ) & Question.question_type.in_(list(GRADABLE_TYPES))


def _ungradable_verified() -> ColumnElement[bool]:
    return (Question.verification_status == VerificationStatus.VERIFIED) & (
        Question.question_type.is_(None) | Question.question_type.not_in(list(GRADABLE_TYPES))
    )


def _served_quiz() -> ColumnElement[bool]:
    """Published, with a served question, and no verified question it cannot grade."""
    of_quiz = Question.quiz_id == Quiz.id
    return (
        (Quiz.status == QuizStatus.PUBLISHED)
        & exists().where(of_quiz, _served_question())
        & ~exists().where(of_quiz, _ungradable_verified())
    )


def _question_count() -> ColumnElement[int]:
    return (
        select(func.count())
        .select_from(Question)
        .where(Question.quiz_id == Quiz.id, _served_question())
        .correlate(Quiz)
        .scalar_subquery()
    )


class QuizRepository:
    """Served-quiz queries and attempt writes, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self) -> int:
        statement = select(func.count()).select_from(Quiz).where(_served_quiz())
        return int(await self._session.scalar(statement) or 0)

    async def page(self, *, offset: int, limit: int) -> Sequence[ListRow]:
        """One page of served quizzes by title, then ``id`` — one statement."""
        statement = (
            select(
                Quiz.id,
                Quiz.title,
                Quiz.topic,
                Quiz.difficulty,
                _question_count().label("question_count"),
            )
            .where(_served_quiz())
            .order_by(Quiz.title, Quiz.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()

    async def find(
        self, quiz_id: uuid.UUID, *, share_lock: bool = False
    ) -> tuple[Quiz, ContentSource | None] | None:
        """A served quiz and its source, if it names one — one statement. With
        ``share_lock`` the quiz row is held ``FOR SHARE`` to the commit, so it cannot be
        edited between grading and the attempt's commit."""
        statement = (
            select(Quiz, ContentSource)
            .outerjoin(ContentSource, Quiz.source_id == ContentSource.id)
            .where(Quiz.id == quiz_id, _served_quiz())
        )
        if share_lock:
            statement = statement.with_for_update(read=True, of=Quiz)
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])

    async def questions(self, quiz_id: uuid.UUID) -> Sequence[QuestionRow]:
        """The served questions as shown before submission: no answer key, no explanation."""
        statement = (
            select(
                Question.id,
                Question.question_type,
                Question.prompt,
                Question.options,
                Question.difficulty,
                Question.updated_at,
            )
            .where(Question.quiz_id == quiz_id, _served_question())
            .order_by(Question.created_at, Question.id)
        )
        return (await self._session.execute(statement)).all()

    async def keyed_questions(self, quiz_id: uuid.UUID) -> Sequence[Question]:
        """The served questions with their answer keys, for grading only, held
        ``FOR SHARE`` to the commit: the version checked, the grading and the stored
        attempt all see the same rows, and an edit waits for the attempt to commit."""
        statement = (
            select(Question)
            .where(Question.quiz_id == quiz_id, _served_question())
            .order_by(Question.created_at, Question.id)
            .with_for_update(read=True)
        )
        return (await self._session.scalars(statement)).all()

    async def served_membership(self, quiz_id: uuid.UUID) -> Sequence[tuple[uuid.UUID, datetime]]:
        """The served questions' ids and update times, read fresh (no lock)."""
        statement = select(Question.id, Question.updated_at).where(
            Question.quiz_id == quiz_id, _served_question()
        )
        return [(row[0], row[1]) for row in (await self._session.execute(statement)).all()]

    async def attempt(self, attempt_id: uuid.UUID) -> QuizAttempt | None:
        attempt: QuizAttempt | None = await self._session.get(QuizAttempt, attempt_id)
        return attempt

    async def attempt_by_key(self, user_id: uuid.UUID, key: str) -> QuizAttempt | None:
        statement = select(QuizAttempt).where(
            QuizAttempt.user_id == user_id, QuizAttempt.idempotency_key == key
        )
        attempt: QuizAttempt | None = await self._session.scalar(statement)
        return attempt

    async def insert_attempt(
        self,
        *,
        user_id: uuid.UUID,
        quiz_id: uuid.UUID,
        key: str,
        score: Decimal,
        total: int,
        correct: int,
        quiz_version: str,
        at: datetime,
    ) -> uuid.UUID | None:
        """The new attempt's id, or None if this user already used ``key``.

        ``ON CONFLICT DO NOTHING`` waits for a concurrent insert of the same key to end:
        if that one commits, nothing is inserted here (REQ-QZ-005).
        """
        statement = (
            insert(QuizAttempt)
            .values(
                user_id=user_id,
                quiz_id=quiz_id,
                score=score,
                total=total,
                correct=correct,
                started_at=None,
                submitted_at=at,
                idempotency_key=key,
                quiz_version=quiz_version,
                created_at=at,
                updated_at=at,
            )
            .on_conflict_do_nothing(
                index_elements=[QuizAttempt.user_id, QuizAttempt.idempotency_key]
            )
            .returning(QuizAttempt.id)
        )
        attempt_id: uuid.UUID | None = (await self._session.execute(statement)).scalar_one_or_none()
        return attempt_id

    async def insert_answers(
        self, attempt_id: uuid.UUID, answers: Sequence[StoredAnswer], *, at: datetime
    ) -> None:
        """One ``answer`` row per question, with the submitted choice and the key and
        explanation it was graded against — one statement."""
        rows = [
            {
                "attempt_id": attempt_id,
                "question_id": a.question_id,
                "given_answer": a.given_answer,
                "is_correct": a.is_correct,
                "correct_answer_snapshot": a.correct_answer,
                "explanation_snapshot": a.explanation,
                "created_at": at,
                "updated_at": at,
            }
            for a in answers
        ]
        await self._session.execute(insert(Answer), rows)

    async def answers(self, attempt_id: uuid.UUID) -> Sequence[Answer]:
        """An attempt's stored answers in question order. The question is joined for its
        ``created_at`` (never updated) and ``id`` only: no current content is read."""
        statement = (
            select(Answer)
            .join(Question, Question.id == Answer.question_id)
            .where(Answer.attempt_id == attempt_id)
            .order_by(Question.created_at, Question.id)
        )
        return (await self._session.scalars(statement)).all()
