"""Concurrent progress events and quiz submissions — REQ-XP-008, REQ-QZ-005.

Each race runs on an app with room in its pool for every request (the suite's default
pool of two would make requests wait on the pool, not on the row locks under test), the
pool warmed first, as ``tests/auth/test_me_delete_races.py`` does. Every wait is bounded
so a failure is reported, never a hang.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.models.quiz import QuizAttempt
from app.domain.gamification.xp_table import FIRST_AWARD, Activity
from tests.auth.conftest import AppFactory, ClientFactory, SignedIn, execute, warm_database_pool
from tests.learn.conftest import Learn
from tests.progress.conftest import (
    Quizzes,
    all_right,
    assert_reconciled,
    detail,
    event,
    items,
    key,
    ledger,
    post_event,
    submit,
)

RACERS = 6
WAIT_S = 30


@pytest.fixture
async def racing(app_for: AppFactory, auth_settings: Settings) -> FastAPI:
    built = app_for(auth_settings.model_copy(update={"db_pool_size": 8}))
    await warm_database_pool(built, RACERS)
    return built


@pytest.fixture
def racer(racing: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(racing)


async def test_simultaneous_repeats_of_one_event_award_exactly_once(
    racer: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module, headers = await learn.module(1), key()
    body = event(module)

    responses = await asyncio.wait_for(
        asyncio.gather(*(post_event(racer, reader, body, headers) for _ in range(RACERS))), WAIT_S
    )

    assert {r.status_code for r in responses} == {200}
    # One applied it; every other returned that original result (spec v3.4 REQ-API-014).
    assert [r.json()["meta"]["replayed"] for r in responses].count(False) == 1
    assert len({str(r.json()["data"]) for r in responses}) == 1
    assert responses[0].json()["data"]["xp_awarded"] == FIRST_AWARD[Activity.LESSON]
    assert len(await ledger(learn.database, reader.user_id)) == 1
    assert len(await items(learn.database, reader.user_id)) == 1
    assert await assert_reconciled(learn.database, reader.user_id) == FIRST_AWARD[Activity.LESSON]


async def test_simultaneous_completions_under_different_keys_award_the_first_once(
    racer: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """Each key is its own event: one full award, at most one repeat award (same activity,
    same local day), and a total that still equals the ledger."""
    module = await learn.module(1)

    responses = await asyncio.wait_for(
        asyncio.gather(*(post_event(racer, reader, event(module)) for _ in range(RACERS))), WAIT_S
    )

    assert {r.status_code for r in responses} == {200}
    rows = await ledger(learn.database, reader.user_id)
    assert [r["event_type"] for r in rows].count("lesson_completed") == 1
    assert [r["event_type"] for r in rows].count("lesson_revisited") <= 1
    assert len(await items(learn.database, reader.user_id)) == 1
    await assert_reconciled(learn.database, reader.user_id)


async def test_simultaneous_submissions_with_one_key_make_one_attempt(
    racer: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await quizzes.quiz()
    await quizzes.question(quiz_id)
    body, headers = all_right(await detail(racer, reader, quiz_id)), key()

    responses = await asyncio.wait_for(
        asyncio.gather(*(submit(racer, reader, quiz_id, body, headers) for _ in range(RACERS))),
        WAIT_S,
    )

    assert sorted(r.status_code for r in responses) == [200] * (RACERS - 1) + [201]
    assert len({r.json()["data"]["id"] for r in responses}) == 1
    assert len({r.json()["data"]["xp_awarded"] for r in responses}) == 1  # the original's
    attempts = await execute(
        quizzes.database, select(QuizAttempt.__table__).where(QuizAttempt.user_id == reader.user_id)
    )
    assert len(attempts) == 1
    assert len(await ledger(quizzes.database, reader.user_id)) == 1
    await assert_reconciled(quizzes.database, reader.user_id)


async def test_simultaneous_first_attempts_under_different_keys_award_the_first_once(
    racer: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await quizzes.quiz()
    await quizzes.question(quiz_id)
    body = all_right(await detail(racer, reader, quiz_id))

    responses = await asyncio.wait_for(
        asyncio.gather(*(submit(racer, reader, quiz_id, body) for _ in range(RACERS))), WAIT_S
    )

    assert {r.status_code for r in responses} == {201}
    rows = await ledger(quizzes.database, reader.user_id)
    assert [r["event_type"] for r in rows].count("quiz_completed") == 1
    assert [r["event_type"] for r in rows].count("quiz_retaken") <= 1
    await assert_reconciled(quizzes.database, reader.user_id)
    assert uuid.UUID(responses[0].json()["data"]["quiz_id"]) == quiz_id
