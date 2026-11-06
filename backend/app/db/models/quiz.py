"""§10.7 — Quiz (4 tables).

``quiz.difficulty`` and ``question.difficulty`` are ``TEXT NULL``: §10 gives
them no type and the specification no vocabulary (ADR 0010, C4).
``answer.given_answer`` holds the submitted choice (``GivenAnswer``), and an attempt
keeps what it was graded against: ``quiz_attempt.quiz_version`` and each answer's
``correct_answer_snapshot`` and ``explanation_snapshot`` (spec v3.4, migration 0008,
ADR 0014). All four are NULL on attempts written before 0008.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import (
    CONTENT_TYPE,
    QUESTION_ORIGIN,
    QUESTION_TYPE,
    QUIZ_STATUS,
    VERIFICATION_STATUS,
    ContentType,
    QuestionOrigin,
    QuestionType,
    QuizStatus,
    VerificationStatus,
)
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.quiz import CorrectAnswer, GivenAnswer, QuestionOptions


class Quiz(Record, Base):
    __tablename__ = "quiz"

    title: Mapped[str | None]
    topic: Mapped[str | None]
    difficulty: Mapped[str | None]  # ADR 0010, C4
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )
    status: Mapped[QuizStatus | None] = mapped_column(QUIZ_STATUS)


class Question(Record, Base):
    """``correct_answer`` MUST NEVER be served before submission (REQ-QZ-001, Phase 15)."""

    __tablename__ = "question"

    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quiz.id", ondelete="CASCADE"))
    question_type: Mapped[QuestionType | None] = mapped_column(QUESTION_TYPE)
    prompt: Mapped[str | None]
    options: Mapped[QuestionOptions | None] = mapped_column(ValidatedJSONB(QuestionOptions))
    correct_answer: Mapped[CorrectAnswer] = mapped_column(ValidatedJSONB(CorrectAnswer))
    explanation: Mapped[str]
    difficulty: Mapped[str | None]  # ADR 0010, C4
    reference_type: Mapped[ContentType | None] = mapped_column(CONTENT_TYPE)
    reference_id: Mapped[uuid.UUID | None]
    origin: Mapped[QuestionOrigin | None] = mapped_column(QUESTION_ORIGIN)
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]


class QuizAttempt(Record, Base):
    __tablename__ = "quiz_attempt"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    quiz_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("quiz.id", ondelete="RESTRICT"))
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    total: Mapped[int | None]
    correct: Mapped[int | None]
    started_at: Mapped[datetime | None]
    submitted_at: Mapped[datetime | None]
    idempotency_key: Mapped[str]
    quiz_version: Mapped[str | None]  # 0008: the scoring.version graded against

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),  # REQ-QZ-005
        CheckConstraint("char_length(quiz_version) = 64", name="quiz_version_digest"),
    )


class Answer(Record, Base):
    __tablename__ = "answer"

    attempt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quiz_attempt.id", ondelete="CASCADE"))
    question_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("question.id", ondelete="RESTRICT")
    )
    given_answer: Mapped[GivenAnswer | None] = mapped_column(ValidatedJSONB(GivenAnswer))
    is_correct: Mapped[bool | None]
    correct_answer_snapshot: Mapped[CorrectAnswer | None] = mapped_column(
        ValidatedJSONB(CorrectAnswer)
    )
    explanation_snapshot: Mapped[str | None]
