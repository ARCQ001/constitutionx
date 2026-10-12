"""Fixtures for progress, XP and quiz endpoints — §22, §23, §24.

The app, test database, Redis database 15 and the signed-in ``reader`` come from the
Learn fixtures (which come from the Articles and authentication fixtures, behind the
existing target guard). Every row written here is **synthetic** (REQ-AGT-003): quiz
titles, prompts, options and explanations are visibly fixture strings, and nothing is a
review — rows are written directly as ``verified`` / ``published`` or not.

Clean-up: each test starts and ends with no ``quiz_attempt`` (its ``answer`` rows
cascade), ``question`` or ``quiz`` row, removed before the Learn fixtures remove the
content rows and the ``database`` fixture removes the users. A user's
``user_progress``, ``xp_event`` and ``progress_item`` rows cascade with the user.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import Depends, FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.progress.dependencies import get_gamification_service
from app.core.deps import get_db_session
from app.db.models.enums import QuestionOrigin, QuestionType, QuizStatus, VerificationStatus
from app.db.models.identity import ProgressItem, UserProgress, XpEvent
from app.db.models.quiz import Question, Quiz, QuizAttempt
from app.repositories.gamification_repo import GamificationRepository
from app.schemas.jsonb.quiz import CorrectAnswer, QuestionOptions
from app.services.gamification_service import GamificationService
from tests.articles.conftest import REVIEWED_AT, auth
from tests.auth.conftest import SignedIn, execute
from tests.learn.conftest import (
    app,
    app_for,
    auth_database_url,
    auth_settings,
    client,
    client_for,
    database,
    learn,
    reader,
    test_database_url,
)

__all__ = [
    "app",
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client",
    "client_for",
    "database",
    "learn",
    "reader",
    "test_database_url",
]

EVENTS = "/api/v1/progress/events"
PROGRESS = "/api/v1/progress"
SUMMARY = "/api/v1/gamification/summary"
QUIZZES = "/api/v1/quizzes"


def key() -> dict[str, str]:
    """A fresh ``Idempotency-Key`` header."""
    return {"Idempotency-Key": f"test-{uuid.uuid4()}"}


def event(
    content_id: uuid.UUID, *, event_type: str = "completed", content: str = "learn_module"
) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "module": "learn" if content == "learn_module" else "articles",
        "content_type": content,
        "content_id": str(content_id),
        "occurred_at": "2026-10-01T08:00:00Z",
        "properties": {},
    }


async def post_event(
    client: AsyncClient,
    user: SignedIn,
    body: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> Response:
    return await client.post(EVENTS, json=body, headers={**auth(user), **(headers or key())})


async def ledger(database: SecretStr, user_id: uuid.UUID) -> list[dict[str, Any]]:
    return await execute(database, select(XpEvent.__table__).where(XpEvent.user_id == user_id))


async def items(database: SecretStr, user_id: uuid.UUID) -> list[dict[str, Any]]:
    return await execute(
        database, select(ProgressItem.__table__).where(ProgressItem.user_id == user_id)
    )


async def totals(database: SecretStr, user_id: uuid.UUID) -> dict[str, Any] | None:
    rows = await execute(
        database, select(UserProgress.__table__).where(UserProgress.user_id == user_id)
    )
    return rows[0] if rows else None


async def assert_reconciled(database: SecretStr, user_id: uuid.UUID) -> int:
    """REQ-XP-003: ``xp_total`` equals ``SUM(xp_event.xp_amount)``; returns the total."""
    (row,) = await execute(
        database,
        select(func.coalesce(func.sum(XpEvent.xp_amount), 0).label("total")).where(
            XpEvent.user_id == user_id
        ),
    )
    stored = await totals(database, user_id)
    assert (stored["xp_total"] if stored else 0) == row["total"]
    return int(row["total"])


def pin_clock(app: FastAPI, now: Callable[[], datetime]) -> None:
    """Every request's ``GamificationService`` reads ``now`` as the application clock."""

    def pinned(
        session: AsyncSession = Depends(get_db_session),  # noqa: B008 - FastAPI dependency
    ) -> GamificationService:
        return GamificationService(GamificationRepository(session), clock=now)

    app.dependency_overrides[get_gamification_service] = pinned


# ------------------------------------------------------------------ quizzes


@dataclass(frozen=True)
class Quizzes:
    """Writes synthetic quizzes and questions; all of them go when a test ends."""

    database: SecretStr
    reviewer_id: uuid.UUID

    async def quiz(
        self, title: str = "Fixture quiz", *, status: QuizStatus = QuizStatus.PUBLISHED
    ) -> uuid.UUID:
        rows = await execute(
            self.database,
            insert(Quiz)
            .values(
                title=title, topic="Fixture topic", difficulty=None, source_id=None, status=status
            )
            .returning(Quiz.id),
        )
        quiz_id: uuid.UUID = rows[0]["id"]
        return quiz_id

    async def question(
        self,
        quiz_id: uuid.UUID,
        kind: QuestionType = QuestionType.MCQ,
        *,
        correct: dict[str, Any] | None = None,
        options: list[str] | None = None,
        status: VerificationStatus = VerificationStatus.VERIFIED,
        created_at: datetime | None = None,
    ) -> uuid.UUID:
        """One synthetic question. MCQ/scenario default to options a–c with ``b``
        correct; ``true_false`` to ``true``."""
        if correct is None:
            correct = (
                {"boolean": True} if kind is QuestionType.TRUE_FALSE else {"option_ids": ["b"]}
            )
        if options is None and kind is not QuestionType.TRUE_FALSE:
            options = ["a", "b", "c"]
        reviewed = status is VerificationStatus.VERIFIED
        values: dict[str, Any] = {
            "quiz_id": quiz_id,
            "question_type": kind,
            "prompt": "Fixture prompt",
            "options": None
            if options is None
            else QuestionOptions.model_validate(
                {"options": [{"id": o, "text": f"Fixture option {o}"} for o in options]}
            ),
            "correct_answer": CorrectAnswer.model_validate(correct),
            "explanation": "Fixture explanation that must stay hidden",
            "difficulty": None,
            "origin": QuestionOrigin.HUMAN,
            "verification_status": status,
            "reviewer_id": self.reviewer_id if reviewed else None,
            "reviewed_at": REVIEWED_AT if reviewed else None,
        }
        if created_at is not None:
            values["created_at"] = created_at
        rows = await execute(
            self.database, insert(Question).values(**values).returning(Question.id)
        )
        question_id: uuid.UUID = rows[0]["id"]
        return question_id


async def _clear_quizzes(database: SecretStr) -> None:
    for model in (QuizAttempt, Question, Quiz):
        await execute(database, delete(model))


@pytest.fixture
async def quizzes(database: SecretStr, reader: SignedIn) -> AsyncIterator[Quizzes]:
    await _clear_quizzes(database)
    yield Quizzes(database, reader.user_id)
    await _clear_quizzes(database)


async def detail(client: AsyncClient, user: SignedIn, quiz_id: uuid.UUID) -> dict[str, Any]:
    response = await client.get(f"{QUIZZES}/{quiz_id}", headers=auth(user))
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()["data"]
    return data


def all_right(quiz: dict[str, Any]) -> dict[str, Any]:
    """A submission answering every fixture question correctly (``b`` / ``true``)."""
    answers = [
        {"question_id": q["id"], "boolean": True}
        if q["question_type"] == "true_false"
        else {"question_id": q["id"], "option_ids": ["b"]}
        for q in quiz["questions"]
    ]
    return {"version": quiz["version"], "answers": answers}


async def submit(
    client: AsyncClient,
    user: SignedIn,
    quiz_id: uuid.UUID | str,
    body: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> Response:
    return await client.post(
        f"{QUIZZES}/{quiz_id}/attempts", json=body, headers={**auth(user), **(headers or key())}
    )


NOW = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
