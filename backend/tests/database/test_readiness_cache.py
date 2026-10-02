"""Redis readiness — REQ-OBS-005, §9.3 (REQ-API-004), REQ-OBS-003; ADR 0011 (K5, B12).

``/health/ready`` checks Redis under the neutral name ``cache``. When Redis
refuses the connection, rejects the credentials or does not answer — with the
database healthy — the probe is the §9.2 envelope ``503 UPSTREAM_UNAVAILABLE``
with only ``cache`` down, and nothing about the provider, host, port, URL or
password reaches the body or the logs.

These live beside the database tests because a healthy database is part of
every scenario here.
"""

from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr

from app.core.redis import RedisClient
from app.db.session import Database
from app.main import create_app
from tests.conftest import SilentServer, rejected_redis_url
from tests.database.conftest import settings_for

READY = "/api/v1/health/ready"
CACHE_DOWN = {
    "code": "UPSTREAM_UNAVAILABLE",
    "message": "The learning service is temporarily unavailable. Please try again shortly.",
    "details": [{"field": "cache", "issue": "down"}, {"field": "database", "issue": "up"}],
}
# Nothing that identifies the provider or the failure may reach the client.
PROVIDER_WORDS = ("redis", "Redis", "Error", "Traceback", "password")


async def _get_ready(app: FastAPI) -> Response:
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            return await client.get(READY)
    finally:
        await app.state.redis.close()
        await app.state.database.dispose()


def _assert_cache_down(
    response: Response, logs: str, identifying: tuple[str, ...], secrets: tuple[str, ...] = ()
) -> None:
    assert response.status_code == 503
    body = response.json()["error"]
    assert {key: body[key] for key in CACHE_DOWN} == CACHE_DOWN
    for word in (*PROVIDER_WORDS, *identifying, *secrets):
        assert word not in response.text
    for word in ("redis://", *secrets):
        assert word not in logs


async def test_ready_lists_cache_and_database(
    test_database_url: SecretStr, test_redis_url: SecretStr
) -> None:
    response = await _get_ready(create_app(settings_for(test_database_url, test_redis_url)))

    assert response.status_code == 200
    assert response.json()["data"]["checks"] == [
        {"name": "cache", "status": "up"},
        {"name": "database", "status": "up"},
    ]


async def test_unreachable_redis_is_503(
    test_database_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """Connection refused: port 9 on loopback has no listener."""
    app = create_app(settings_for(test_database_url, "redis://127.0.0.1:9/15"))

    response = await _get_ready(app)

    _assert_cache_down(response, capsys.readouterr().out, ("127.0.0.1",))


async def test_rejected_redis_credentials_are_503(
    test_database_url: SecretStr, test_redis_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real server refuses the login: a user that does not exist."""
    rejected, unknown_user, wrong_password = rejected_redis_url(test_redis_url)

    response = await _get_ready(create_app(settings_for(test_database_url, rejected)))

    _assert_cache_down(
        response, capsys.readouterr().out, (unknown_user,), secrets=(wrong_password,)
    )


async def test_silent_redis_times_out_to_503(
    test_database_url: SecretStr, silent_server: SilentServer, capsys: pytest.CaptureFixture[str]
) -> None:
    """A server that accepts the connection and never answers."""
    app = create_app(settings_for(test_database_url, f"redis://127.0.0.1:{silent_server.port}/15"))

    started = time.perf_counter()
    response = await _get_ready(app)
    elapsed = time.perf_counter() - started

    _assert_cache_down(response, capsys.readouterr().out, (str(silent_server.port),))
    assert elapsed < 5  # bounded by the 1 s Redis socket timeout, not redis-py's 5 s default


async def test_building_and_starting_the_app_opens_no_redis_connection(
    silent_server: SilentServer,
) -> None:
    """The client connects lazily: nothing reaches Redis until it is used."""
    app = create_app(
        settings_for(
            "postgresql+asyncpg://placeholder@127.0.0.1:9/unused",
            f"redis://127.0.0.1:{silent_server.port}/15",
        )
    )

    async with app.router.lifespan_context(app):
        assert silent_server.accepted == []

    assert silent_server.accepted == []


async def test_shutdown_closes_redis_then_disposes_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    async def close(_: RedisClient) -> None:
        calls.append("redis")

    async def dispose(_: Database) -> None:
        calls.append("database")

    monkeypatch.setattr(RedisClient, "close", close)
    monkeypatch.setattr(Database, "dispose", dispose)
    app = create_app(settings_for("postgresql+asyncpg://placeholder@127.0.0.1:9/unused"))

    async with app.router.lifespan_context(app):
        assert calls == []

    assert calls == ["redis", "database"]


async def test_the_database_is_disposed_even_if_closing_redis_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed: list[bool] = []

    async def failing_close(_: RedisClient) -> None:
        raise RuntimeError("close failed")

    async def dispose(_: Database) -> None:
        disposed.append(True)

    monkeypatch.setattr(RedisClient, "close", failing_close)
    monkeypatch.setattr(Database, "dispose", dispose)
    app = create_app(settings_for("postgresql+asyncpg://placeholder@127.0.0.1:9/unused"))

    with pytest.raises(RuntimeError):
        async with app.router.lifespan_context(app):
            pass

    assert disposed == [True]
