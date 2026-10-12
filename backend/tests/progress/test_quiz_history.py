"""Quiz attempt history against the real database and Redis — REQ-QZ-005, REQ-QZ-006
(spec v3.4, ADR 0014): replays from the attempt's own snapshot, legacy attempts, and
grading under concurrent content changes."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import insert, select, text, update

from app.db.models.enums import QuestionType, VerificationStatus
from app.db.models.identity import XpEvent
from app.db.models.quiz import Answer, Question, QuizAttempt
from app.domain.gamification.xp_table import (
    Activity,
    first_award,
    ledger_key,
)
from app.repositories.quiz_repo import QuizRepository
from app.schemas.jsonb.quiz import CorrectAnswer
from tests.auth.conftest import SignedIn, execute
from tests.conftest import _empty_owned_database
from tests.progress.conftest import (
    Quizzes,
    all_right,
    detail,
    key,
    ledger,
    submit,
)

HIDDEN = "Fixture explanation that must stay hidden"
WAIT_S = 30  # bounds every wait: a failure is reported, never a hang


async def _attempts(database: SecretStr, user_id: uuid.UUID) -> list[dict[str, object]]:
    return await execute(
        database, select(QuizAttempt.__table__).where(QuizAttempt.user_id == user_id)
    )


async def _quiz(quizzes: Quizzes, *kinds: QuestionType) -> uuid.UUID:
    quiz_id = await quizzes.quiz()
    for kind in kinds or (QuestionType.MCQ, QuestionType.TRUE_FALSE):
        await quizzes.question(quiz_id, kind)
    return quiz_id


async def test_a_replay_is_unchanged_after_a_question_is_withdrawn(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, owned_redis: SecretStr
) -> None:
    quiz_id = await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()
    first = (await submit(client, reader, quiz_id, body, headers)).json()["data"]
    await execute(
        quizzes.database,
        update(Question)
        .where(Question.id == uuid.UUID(first["answers"][0]["question_id"]))
        .values(verification_status=VerificationStatus.RETIRED),
    )
    _empty_owned_database(owned_redis.get_secret_value())  # no cached copy to lean on

    again = (await submit(client, reader, quiz_id, body, headers)).json()["data"]

    assert again == first


async def test_after_redis_loses_the_key_a_retry_returns_the_stored_attempt(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, owned_redis: SecretStr
) -> None:
    """``quiz_attempt (user_id, idempotency_key)`` is durable: no new attempt or XP."""
    quiz_id = await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()
    first = await submit(client, reader, quiz_id, body, headers)
    _empty_owned_database(owned_redis.get_secret_value())

    again = await submit(client, reader, quiz_id, body, headers)

    assert again.status_code == 200
    assert again.json()["data"] == first.json()["data"]
    assert len(await _attempts(quizzes.database, reader.user_id)) == 1
    assert len(await ledger(quizzes.database, reader.user_id)) == 1


async def test_a_replay_is_unchanged_after_keys_and_explanations_are_rewritten(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, owned_redis: SecretStr
) -> None:
    """Replays read the attempt's own snapshot: no current text, key or timestamp."""
    quiz_id = await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()
    first = (await submit(client, reader, quiz_id, body, headers)).json()["data"]
    await execute(
        quizzes.database,
        update(Question)
        .where(Question.quiz_id == quiz_id)
        .values(explanation="Fixture explanation rewritten", prompt="Fixture prompt rewritten"),
    )
    await execute(
        quizzes.database,
        update(Question)
        .where(Question.quiz_id == quiz_id, Question.question_type == QuestionType.TRUE_FALSE)
        .values(correct_answer=CorrectAnswer.model_validate({"boolean": False})),
    )
    _empty_owned_database(owned_redis.get_secret_value())

    again = (await submit(client, reader, quiz_id, body, headers)).json()["data"]

    assert again == first
    assert "rewritten" not in str(again)


async def test_a_legacy_attempt_replays_its_known_score_and_award_only(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    """Written before 0008: no record, version, choices or snapshots. Nothing is made up
    from current content; the stored score and the XP its ledger rows hold are kept."""
    quiz_id = await _quiz(quizzes, QuestionType.TRUE_FALSE)
    (question,) = await execute(
        quizzes.database, select(Question.id).where(Question.quiz_id == quiz_id)
    )
    at = datetime(2026, 9, 30, 8, 0, tzinfo=UTC)
    rows = await execute(
        quizzes.database,
        insert(QuizAttempt)
        .values(
            user_id=reader.user_id,
            quiz_id=quiz_id,
            score=Decimal("100.00"),
            total=1,
            correct=1,
            submitted_at=at,
            idempotency_key="legacy-key-0001",
        )
        .returning(QuizAttempt.id),
    )
    await execute(
        quizzes.database,
        insert(Answer).values(
            attempt_id=rows[0]["id"], question_id=question["id"], is_correct=True
        ),
    )
    award = first_award(Activity.QUIZ, quiz_id, correct=1)
    await execute(
        quizzes.database,
        insert(XpEvent).values(
            user_id=reader.user_id,
            event_type=award.event_type.value,
            activity_id=award.activity_id,
            xp_amount=award.amount,
            idempotency_key=ledger_key(reader.user_id, award),
            created_at=at,
        ),
    )
    body = all_right(await detail(client, reader, quiz_id))

    replay = await submit(client, reader, quiz_id, body, {"Idempotency-Key": "legacy-key-0001"})

    assert replay.status_code == 200
    data = replay.json()["data"]
    assert data["history_available"] is False
    assert (data["score"], data["correct"], data["total"], data["xp_awarded"]) == (
        100.0,
        1,
        1,
        award.amount,
    )
    assert data["answers"] == [
        {
            "question_id": str(question["id"]),
            "given_answer": None,
            "is_correct": True,
            "correct_answer": None,
            "explanation": None,
        }
    ]
    assert len(await _attempts(quizzes.database, reader.user_id)) == 1


async def _until_a_lock_waiter(database: SecretStr) -> None:
    """Poll for a session waiting on a lock, each poll in its own transaction:
    ``pg_stat_activity`` is a per-transaction snapshot, so one long transaction would keep
    reading the state of its first poll."""
    query = text(
        "SELECT count(*) AS n FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + WAIT_S
    while (await execute(database, query))[0]["n"] < 1:
        assert time.monotonic() < deadline, "the edit never waited on the attempt's locks"
        await asyncio.sleep(0.02)


class _MembershipGate:
    """Holds the next served-membership re-read — after grading, with the quiz and its
    questions held FOR SHARE and the account lock taken — until released."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.entered, self.release = asyncio.Event(), asyncio.Event()
        original = QuizRepository.served_membership
        gate = self

        async def held(repo: QuizRepository, quiz_id: uuid.UUID) -> object:
            gate.entered.set()
            await gate.release.wait()
            return await original(repo, quiz_id)

        monkeypatch.setattr(QuizRepository, "served_membership", held)


async def test_a_question_inserted_during_grading_makes_the_attempt_stale(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Row locks cannot block an insert; the membership re-read catches it: 409 and
    nothing written."""
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))
    gate = _MembershipGate(monkeypatch)

    submitting = asyncio.create_task(submit(client, reader, quiz_id, body))
    try:
        await asyncio.wait_for(gate.entered.wait(), WAIT_S)
        await asyncio.wait_for(quizzes.question(quiz_id), WAIT_S)  # not blocked: it commits
    finally:
        gate.release.set()
    response = await asyncio.wait_for(submitting, WAIT_S)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_QUIZ_CHANGED"
    assert await _attempts(quizzes.database, reader.user_id) == []
    assert await ledger(quizzes.database, reader.user_id) == []


async def test_an_edit_during_grading_waits_and_the_attempt_keeps_its_snapshot(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A graded question is held FOR SHARE: the edit waits for the attempt to commit, and
    the attempt stores what it was graded against."""
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))
    gate = _MembershipGate(monkeypatch)
    edit = (
        update(Question)
        .where(Question.quiz_id == quiz_id)
        .values(explanation="Fixture explanation edited")
    )

    submitting = asyncio.create_task(submit(client, reader, quiz_id, body))
    try:
        await asyncio.wait_for(gate.entered.wait(), WAIT_S)
        editing = asyncio.create_task(execute(quizzes.database, edit))
        await _until_a_lock_waiter(quizzes.database)  # the edit waits on the share locks
        assert not editing.done()
    finally:
        gate.release.set()
        response = await asyncio.wait_for(submitting, WAIT_S)
    await asyncio.wait_for(editing, WAIT_S)

    assert response.status_code == 201
    assert {a["explanation"] for a in response.json()["data"]["answers"]} == {HIDDEN}
    rows = await execute(quizzes.database, select(Answer.explanation_snapshot))
    assert {r["explanation_snapshot"] for r in rows} == {HIDDEN}
