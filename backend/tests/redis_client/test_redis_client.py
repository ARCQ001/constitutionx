"""The Redis client — §8.2; ADR 0011 (K5, B12, D16).

Runs against a real Redis: the suite's own logical database (``TEST_REDIS_URL``).
Every failure — refused, rejected credentials, a silent server, an error reply —
must fail closed as ``UPSTREAM_UNAVAILABLE``, quickly, without a retry, and
without the URL or a password reaching the logs or the client.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from typing import Annotated

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from redis.asyncio import Redis

from app.core.deps import get_redis
from app.core.errors import AppError, ErrorCode
from app.core.logging import JsonFormatter
from app.core.redis import RedisClient
from app.main import create_app
from tests.conftest import PLACEHOLDER_DSN, SilentServer, rejected_redis_url
from tests.database.conftest import settings_for

REFUSED_URL = "redis://127.0.0.1:9/15"  # discard port: no listener


@pytest.fixture
async def client_for() -> AsyncIterator[list[RedisClient]]:
    """Collects the clients a test builds and closes each afterwards."""
    built: list[RedisClient] = []
    yield built
    for client in built:
        await client.close()


def _client(built: list[RedisClient], url: str | SecretStr) -> RedisClient:
    client = RedisClient(settings_for(PLACEHOLDER_DSN, url))
    built.append(client)
    return client


async def _ping(redis: Redis) -> bool:
    return bool(await redis.ping())


async def test_ping_answers(owned_redis: SecretStr, client_for: list[RedisClient]) -> None:
    await _client(client_for, owned_redis).ping()


async def test_run_round_trips_on_the_owned_database(
    owned_redis: SecretStr, client_for: list[RedisClient]
) -> None:
    client = _client(client_for, owned_redis)

    async def write(redis: Redis) -> None:
        await redis.set("cx:test:round-trip", "value", px=5000)

    async def read(redis: Redis) -> bytes | None:
        value = await redis.get("cx:test:round-trip")
        return value if isinstance(value, bytes) else None

    await client.run(write)

    assert await client.run(read) == b"value"


async def test_refused_connection_fails_closed(client_for: list[RedisClient]) -> None:
    with pytest.raises(AppError) as excinfo:
        await _client(client_for, REFUSED_URL).run(_ping)

    assert excinfo.value.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_rejected_credentials_fail_closed(
    test_redis_url: SecretStr, client_for: list[RedisClient]
) -> None:
    url, _, _ = rejected_redis_url(test_redis_url)

    with pytest.raises(AppError) as excinfo:
        await _client(client_for, url).run(_ping)

    assert excinfo.value.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_an_error_reply_fails_closed(
    owned_redis: SecretStr, client_for: list[RedisClient]
) -> None:
    """ADR 0011: any Redis error becomes 503, an error reply included."""

    async def wrong_type(redis: Redis) -> int:
        await redis.set("cx:test:a-string", "value", px=5000)
        return int(await redis.lpush("cx:test:a-string", "item"))  # WRONGTYPE reply

    with pytest.raises(AppError) as excinfo:
        await _client(client_for, owned_redis).run(wrong_type)

    assert excinfo.value.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_a_silent_server_times_out_once_without_retrying(
    silent_server: SilentServer, client_for: list[RedisClient]
) -> None:
    """1 s socket timeout and no retry: one connection attempt, a prompt failure."""
    client = _client(client_for, f"redis://127.0.0.1:{silent_server.port}/15")

    started = time.perf_counter()
    with pytest.raises(AppError) as excinfo:
        await client.run(_ping)
    elapsed = time.perf_counter() - started

    assert excinfo.value.code is ErrorCode.UPSTREAM_UNAVAILABLE
    assert elapsed < 3
    assert len(silent_server.accepted) == 1  # no reconnect: retries are off


async def test_failures_are_logged_by_type_without_the_url_or_password(
    test_redis_url: SecretStr, client_for: list[RedisClient], caplog: pytest.LogCaptureFixture
) -> None:
    """One ``redis_unavailable`` record, rendered by the application's formatter."""
    url, user, password = rejected_redis_url(test_redis_url)

    with caplog.at_level(logging.ERROR, logger="app.redis"), pytest.raises(AppError):
        await _client(client_for, url).run(_ping)

    records = [r for r in caplog.records if r.name == "app.redis"]
    assert [r.getMessage() for r in records] == ["redis_unavailable"]
    line = JsonFormatter().format(records[0])
    assert '"event": "redis_unavailable"' in line
    assert '"error_code": "UPSTREAM_UNAVAILABLE"' in line
    assert '"exc_type": "AuthenticationError"' in line
    for secret in (password, user, "redis://", url):
        assert secret not in line


def test_the_client_exposes_only_its_guarded_interface() -> None:
    """Callers get ``run``, ``ping`` and ``close``; the driver stays private."""
    public = {name for name in vars(RedisClient) if not name.startswith("_")}

    assert public == {"run", "ping", "close"}


async def test_a_request_gets_the_503_envelope_without_provider_detail(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(settings_for(PLACEHOLDER_DSN, REFUSED_URL))

    @app.get("/probe/cache")
    async def probe(redis: Annotated[RedisClient, Depends(get_redis)]) -> dict[str, bool]:
        return {"pong": await redis.run(_ping)}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as http:
            response = await http.get("/probe/cache")
    finally:
        await app.state.redis.close()

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "UPSTREAM_UNAVAILABLE"
    assert error["message"] == (
        "The learning service is temporarily unavailable. Please try again shortly."
    )
    assert error["request_id"] == response.headers["X-Request-ID"]
    for word in ("redis", "Redis", "127.0.0.1", "Error", "Traceback"):
        assert word not in response.text
    assert "redis://" not in capsys.readouterr().out


async def test_a_request_reaches_redis_through_the_provider(owned_redis: SecretStr) -> None:
    app = create_app(settings_for(PLACEHOLDER_DSN, owned_redis))

    @app.get("/probe/cache")
    async def probe(redis: Annotated[RedisClient, Depends(get_redis)]) -> dict[str, bool]:
        return {"pong": await redis.run(_ping)}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as http:
            response = await http.get("/probe/cache")
    finally:
        await app.state.redis.close()

    assert response.status_code == 200
    assert response.json() == {"pong": True}
