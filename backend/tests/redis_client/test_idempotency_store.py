"""The idempotency result cache against a real Redis — §9.5; ADR 0011 (B12, D16), ADR 0014.

Runs on the suite's own Redis logical database (``owned_redis``), never ``REDIS_URL``.
The cache is not authoritative: an unreachable Redis is a miss, never a 503.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
from pydantic import SecretStr
from redis import Redis as SyncRedis

from app.core.idempotency import CACHE_SECONDS, Cached, Endpoint, ResultCache
from app.core.redis import RedisClient
from tests.conftest import PLACEHOLDER_DSN, REDIS_OWNERSHIP_MARKER
from tests.database.conftest import settings_for

REFUSED_URL = "redis://127.0.0.1:9/15"


@pytest.fixture
async def client(owned_redis: SecretStr) -> AsyncIterator[RedisClient]:
    built = RedisClient(settings_for(PLACEHOLDER_DSN, owned_redis))
    yield built
    await built.close()


def _keys(url: SecretStr) -> set[str]:
    with SyncRedis.from_url(url.get_secret_value(), socket_timeout=2) as redis:
        return {key.decode() for key in redis.keys("*")} - {REDIS_OWNERSHIP_MARKER}


def _ttl(url: SecretStr, key: str) -> int:
    with SyncRedis.from_url(url.get_secret_value(), socket_timeout=2) as redis:
        return int(redis.ttl(key))


async def test_a_committed_result_is_cached_for_the_window(
    owned_redis: SecretStr, client: RedisClient
) -> None:
    cache, user = ResultCache(client), uuid.uuid4()

    await cache.put(Endpoint.PROGRESS_EVENTS, user, "key-00000001", "fp-a", {"xp_awarded": 5})

    (key,) = _keys(owned_redis)
    assert key.startswith("cx:idem:{") and key.endswith("}")
    assert str(user) not in key
    assert CACHE_SECONDS - 5 < _ttl(owned_redis, key) <= CACHE_SECONDS
    assert await cache.get(Endpoint.PROGRESS_EVENTS, user, "key-00000001") == Cached(
        "fp-a", {"xp_awarded": 5}
    )


async def test_a_miss_and_another_scope_are_none(client: RedisClient) -> None:
    cache, user = ResultCache(client), uuid.uuid4()
    await cache.put(Endpoint.QUIZ_ATTEMPTS, user, "key-00000001", "fp-a", {"x": 1})

    assert await cache.get(Endpoint.QUIZ_ATTEMPTS, user, "key-00000002") is None
    assert await cache.get(Endpoint.PROGRESS_EVENTS, user, "key-00000001") is None
    assert await cache.get(Endpoint.QUIZ_ATTEMPTS, uuid.uuid4(), "key-00000001") is None


async def test_an_unreachable_redis_is_a_miss_and_a_silent_write() -> None:
    client = RedisClient(settings_for(PLACEHOLDER_DSN, REFUSED_URL))
    try:
        cache = ResultCache(client)
        assert await cache.get(Endpoint.PROGRESS_EVENTS, uuid.uuid4(), "key-00000001") is None
        await cache.put(Endpoint.PROGRESS_EVENTS, uuid.uuid4(), "key-00000001", "fp", {"x": 1})
    finally:
        await client.close()
