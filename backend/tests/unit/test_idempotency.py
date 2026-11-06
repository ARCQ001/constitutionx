"""The idempotency result cache and fingerprint — §9.5; spec v3.4, ADR 0014.

The cache is not authoritative: these tests pin that a miss, a lost key or any Redis
failure is simply "not cached", and that a failed write after a commit is logged, never
raised. The durable binding is ``request_idempotency`` (``tests/progress/``). The real
Redis runs in ``tests/redis_client/test_idempotency_store.py``.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.core.errors import AppError, ErrorCode
from app.core.idempotency import CACHE_SECONDS, Cached, Endpoint, ResultCache, fingerprint

USER = uuid.UUID(int=7)


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.expiry: dict[str, int] = {}

    async def get(self, key: str) -> bytes | None:
        return self.values.get(key)

    async def set(self, key: str, value: str, *, ex: int) -> None:
        self.values[key] = value.encode()
        self.expiry[key] = ex


class _FakeClient:
    def __init__(self) -> None:
        self.redis = _FakeRedis()
        self.fail = False

    async def run[T](self, operation: Callable[[Any], Awaitable[T]]) -> T:
        if self.fail:
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)
        return await operation(self.redis)


def _cache() -> tuple[ResultCache, _FakeClient]:
    client = _FakeClient()
    return ResultCache(client), client  # type: ignore[arg-type]


async def test_a_committed_result_is_cached_for_the_section_9_5_window() -> None:
    cache, client = _cache()

    await cache.put(Endpoint.PROGRESS_EVENTS, USER, "key-00000001", "fp-a", {"xp_awarded": 5})

    (name,) = client.redis.values
    assert client.redis.expiry[name] == CACHE_SECONDS == 86_400
    assert str(USER) not in name and "key-00000001" not in name  # stored as a digest
    assert await cache.get(Endpoint.PROGRESS_EVENTS, USER, "key-00000001") == Cached(
        "fp-a", {"xp_awarded": 5}
    )


async def test_a_key_is_scoped_to_its_user_and_endpoint() -> None:
    cache, _ = _cache()
    await cache.put(Endpoint.PROGRESS_EVENTS, USER, "key-00000001", "fp-a", {"x": 1})

    assert await cache.get(Endpoint.PROGRESS_EVENTS, uuid.uuid4(), "key-00000001") is None
    assert await cache.get(Endpoint.QUIZ_ATTEMPTS, USER, "key-00000001") is None


async def test_a_redis_failure_on_read_is_a_miss_not_an_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cache, client = _cache()
    await cache.put(Endpoint.QUIZ_ATTEMPTS, USER, "key-00000001", "fp-a", {"x": 1})
    client.fail = True

    with caplog.at_level(logging.WARNING, logger="app.idempotency"):
        assert await cache.get(Endpoint.QUIZ_ATTEMPTS, USER, "key-00000001") is None

    assert "idempotency_cache_unavailable" in [r.getMessage() for r in caplog.records]


async def test_a_failed_write_after_the_commit_is_logged_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cache, client = _cache()
    client.fail = True

    with caplog.at_level(logging.WARNING, logger="app.idempotency"):
        await cache.put(Endpoint.PROGRESS_EVENTS, USER, "key-00000001", "fp-a", {"x": 1})

    assert [r.getMessage() for r in caplog.records] == ["idempotency_result_not_cached"]


async def test_an_unreadable_entry_is_a_miss(caplog: pytest.LogCaptureFixture) -> None:
    cache, client = _cache()
    await cache.put(Endpoint.PROGRESS_EVENTS, USER, "key-00000001", "fp-a", {"x": 1})
    (name,) = client.redis.values
    client.redis.values[name] = json.dumps({"unexpected": True}).encode()

    with caplog.at_level(logging.WARNING, logger="app.idempotency"):
        assert await cache.get(Endpoint.PROGRESS_EVENTS, USER, "key-00000001") is None

    assert "idempotency_cache_unreadable" in [r.getMessage() for r in caplog.records]


def test_the_fingerprint_ignores_key_order_and_spacing() -> None:
    one = fingerprint({"a": 1, "b": [1, 2], "c": {"d": None}})
    two = fingerprint(json.loads('{ "c": {"d": null}, "b": [1, 2], "a": 1 }'))

    assert one == two
    assert fingerprint({"a": 1, "b": [2, 1], "c": {"d": None}}) != one
