"""Durable request idempotency for ``POST /progress/events`` against the real database
and Redis — §9.5 REQ-API-014 (spec v3.4, ADR 0014): Redis loss at any age, changed
payloads, user and endpoint scope, lost responses, rollbacks and cache-write failures.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core.errors import AppError, ErrorCode
from app.core.idempotency import ResultCache
from app.db.models.identity import RequestIdempotency
from app.domain.gamification.xp_table import FIRST_AWARD, REPEAT_AWARD, Activity
from app.repositories.idempotency_repo import IdempotencyRepository
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.conftest import _empty_owned_database
from tests.learn.conftest import Learn
from tests.progress.conftest import (
    NOW,
    Quizzes,
    all_right,
    assert_reconciled,
    detail,
    event,
    items,
    key,
    ledger,
    pin_clock,
    post_event,
    submit,
)

NOT_FOUND = "RESOURCE_NOT_FOUND"


# ------------------------------------------------- durable identities (Redis lost)


def _lose_redis(owned_redis: SecretStr) -> None:
    """Redis forgets every cached result, as after eviction or the 24-hour expiry. The
    ownership marker is kept: the suite's own database only (``owned_redis``)."""
    _empty_owned_database(owned_redis.get_secret_value())


async def test_after_redis_loses_the_key_a_retried_repeat_earns_nothing_the_same_day(
    client: AsyncClient, learn: Learn, reader: SignedIn, owned_redis: SecretStr
) -> None:
    module, repeat_key = await learn.module(1), key()
    await post_event(client, reader, event(module))
    body = event(module)
    original = await post_event(client, reader, body, repeat_key)
    assert original.json()["data"]["xp_awarded"] == REPEAT_AWARD[Activity.LESSON]
    _lose_redis(owned_redis)

    retried = await post_event(client, reader, body, repeat_key)

    assert retried.json()["data"] == original.json()["data"]
    assert retried.json()["meta"] == {"replayed": True}
    total = await assert_reconciled(learn.database, reader.user_id)
    assert total == FIRST_AWARD[Activity.LESSON] + REPEAT_AWARD[Activity.LESSON]


@pytest.mark.parametrize("days_later", [0, 1, 45], ids=["same day", "next day", "45 days"])
async def test_after_redis_loses_the_key_a_retried_first_completion_is_the_original(
    app: FastAPI,
    client: AsyncClient,
    learn: Learn,
    reader: SignedIn,
    owned_redis: SecretStr,
    days_later: int,
) -> None:
    """Durable: the ``request_idempotency`` row answers at any delay an offline queue may
    have, with the original result and no new award."""
    instant = {"now": NOW}
    pin_clock(app, lambda: instant["now"])
    module, headers = await learn.module(1), key()
    body = event(module)
    original = await post_event(client, reader, body, headers)
    _lose_redis(owned_redis)
    instant["now"] = NOW + timedelta(days=days_later)

    retried = await post_event(client, reader, body, headers)

    assert retried.status_code == 200
    assert retried.json()["data"] == original.json()["data"]
    assert retried.json()["meta"] == {"replayed": True}
    assert len(await ledger(learn.database, reader.user_id)) == 1
    assert await assert_reconciled(learn.database, reader.user_id) == FIRST_AWARD[Activity.LESSON]


async def test_after_redis_loses_the_key_another_payload_is_still_409(
    client: AsyncClient, learn: Learn, reader: SignedIn, owned_redis: SecretStr
) -> None:
    module, other, headers = await learn.module(1), await learn.module(2), key()
    body = event(module)
    await post_event(client, reader, body, headers)
    _lose_redis(owned_redis)

    for changed in (event(other), {**body, "event_type": "started"}, event(module)):
        response = await post_event(client, reader, changed, headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    assert len(await items(learn.database, reader.user_id)) == 1


async def test_a_key_is_separate_per_user_and_per_endpoint(
    client: AsyncClient,
    learn: Learn,
    reader: SignedIn,
    database: SecretStr,
    quizzes: Quizzes,
) -> None:
    other = await sign_in(client, database, "other@example.org")
    module, headers = await learn.module(1), key()
    quiz_id = await quizzes.quiz()
    await quizzes.question(quiz_id)
    answers = all_right(await detail(client, reader, quiz_id))

    mine = await post_event(client, reader, event(module), headers)
    theirs = await post_event(client, other, event(module), headers)
    quiz = await submit(client, reader, quiz_id, answers, headers)

    assert (mine.status_code, theirs.status_code, quiz.status_code) == (200, 200, 201)
    assert theirs.json()["meta"] == {"replayed": False}
    assert len(await execute(database, select(RequestIdempotency.__table__))) == 3


async def test_a_lost_response_is_recovered_by_retrying_the_key(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """The client never saw the answer: the retry gets the original, nothing twice."""
    module, headers = await learn.module(1), key()
    body = event(module)
    await post_event(client, reader, body, headers)  # its answer lost in transit

    retried = await post_event(client, reader, body, headers)

    assert retried.json()["meta"] == {"replayed": True}
    assert retried.json()["data"]["xp_awarded"] == FIRST_AWARD[Activity.LESSON]
    assert len(await ledger(learn.database, reader.user_id)) == 1


async def test_a_rolled_back_repeat_keeps_its_reward_on_retry(
    client: AsyncClient, learn: Learn, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No durable success survives a rollback and nothing in Redis reserves the key, so
    the retry is a first request and still earns the repeat award (no under-award)."""
    module, headers = await learn.module(1), key()
    await post_event(client, reader, event(module))
    body = event(module)
    real = IdempotencyRepository.insert

    async def failing(*_: object, **__: object) -> None:
        raise RuntimeError("injected after the effects, before the commit")

    monkeypatch.setattr(IdempotencyRepository, "insert", failing)
    assert (await post_event(client, reader, body, headers)).status_code == 500
    monkeypatch.setattr(IdempotencyRepository, "insert", real)

    retried = await post_event(client, reader, body, headers)

    assert retried.json()["meta"] == {"replayed": False}
    assert retried.json()["data"]["xp_awarded"] == REPEAT_AWARD[Activity.LESSON]
    total = await assert_reconciled(learn.database, reader.user_id)
    assert total == FIRST_AWARD[Activity.LESSON] + REPEAT_AWARD[Activity.LESSON]


async def test_a_cache_write_failure_after_commit_changes_nothing(
    client: AsyncClient, learn: Learn, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, headers = await learn.module(1), key()
    body = event(module)

    async def unavailable(*_: object, **__: object) -> None:
        raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)

    monkeypatch.setattr(ResultCache, "put", _failing_put(unavailable))
    first = await post_event(client, reader, body, headers)
    again = await post_event(client, reader, body, headers)

    assert first.status_code == 200
    assert again.json()["data"] == first.json()["data"]
    assert again.json()["meta"] == {"replayed": True}
    assert len(await ledger(learn.database, reader.user_id)) == 1


def _failing_put(unavailable: Any) -> Any:
    """``ResultCache.put`` whose Redis write fails: the real method's own handling runs."""
    real = ResultCache.put

    async def put(self: ResultCache, *args: Any) -> None:
        redis = self._redis
        original_run = redis.run

        async def run(operation: Any) -> Any:
            await unavailable()
            return await original_run(operation)

        redis.run = run  # type: ignore[method-assign]
        try:
            await real(self, *args)
        finally:
            redis.run = original_run  # type: ignore[method-assign]

    return put
