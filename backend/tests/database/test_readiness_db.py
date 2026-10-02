"""Database readiness — REQ-OBS-005, §9.3 (REQ-API-004), REQ-OBS-003, P3-D19, P3-D21.

``/health/ready`` checks the database under the neutral name ``database``.
When the database is unreachable, rejects the credentials or does not answer,
the probe is the §9.2 error envelope ``503 UPSTREAM_UNAVAILABLE`` and nothing
about the provider, driver, host, port or DSN reaches the body or the logs.

These tests run with a healthy Redis (the suite's own database, ADR 0011), so
the ``cache`` check is up and only the database decides the outcome. Redis
failures are covered in ``test_readiness_cache.py``.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.db.session import Database
from app.main import create_app
from tests.database.conftest import settings_for

READY = "/api/v1/health/ready"
DOWN_BODY = {
    "code": "UPSTREAM_UNAVAILABLE",
    "message": "The learning service is temporarily unavailable. Please try again shortly.",
    "details": [{"field": "cache", "issue": "up"}, {"field": "database", "issue": "down"}],
}
# Nothing that identifies the provider, driver or failure may reach the client.
PROVIDER_WORDS = ("postgres", "asyncpg", "sqlalchemy", "password", "Error", "Traceback")


async def _get_ready(app: FastAPI) -> Response:
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            return await client.get(READY)
    finally:
        await app.state.redis.close()
        await app.state.database.dispose()


def _assert_down_without_leaks(
    response: Response, logs: str, identifying: tuple[str, ...], secrets: tuple[str, ...] = ()
) -> None:
    """The client sees the envelope only; the logs never carry a DSN or a password."""
    assert response.status_code == 503
    body = response.json()["error"]
    assert {key: body[key] for key in DOWN_BODY} == DOWN_BODY
    for word in (*PROVIDER_WORDS, *identifying, *secrets):
        assert word not in response.text
    for word in ("postgresql+asyncpg://", *secrets):
        assert word not in logs


async def test_ready_when_the_database_answers(
    test_database_url: SecretStr, test_redis_url: SecretStr
) -> None:
    response = await _get_ready(create_app(settings_for(test_database_url, test_redis_url)))

    assert response.status_code == 200
    assert response.json() == {
        "data": {
            "status": "ready",
            "checks": [
                {"name": "cache", "status": "up"},
                {"name": "database", "status": "up"},
            ],
        },
        "meta": {},
    }


async def test_unreachable_database_is_503(
    test_redis_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """Connection refused: port 9 on loopback has no listener."""
    response = await _get_ready(
        create_app(settings_for("postgresql+asyncpg://nobody@127.0.0.1:9/nothing", test_redis_url))
    )

    _assert_down_without_leaks(response, capsys.readouterr().out, ("127.0.0.1", "nobody"))


async def test_rejected_login_is_503(
    test_database_url: SecretStr, test_redis_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """The real server refuses the login: a role that does not exist.

    An unknown role is refused under every authentication method. A wrong
    password is not: the CI service uses trust authentication, which accepts
    any password, so this test must not depend on one being checked.
    """
    real = make_url(test_database_url.get_secret_value())  # URL's repr masks the password
    unknown_role = f"no_such_role_{uuid.uuid4().hex}"
    wrong_password = f"wrong-{uuid.uuid4().hex}"
    rejected = real.set(username=unknown_role, password=wrong_password).render_as_string(
        hide_password=False
    )

    response = await _get_ready(create_app(settings_for(rejected, test_redis_url)))

    identifying = tuple(part for part in (unknown_role, real.database, real.host) if part)
    _assert_down_without_leaks(
        response, capsys.readouterr().out, identifying, secrets=(wrong_password,)
    )


async def test_silent_database_times_out_to_503(
    test_redis_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """A server that accepts the connection and never answers: the 2 s timeout decides."""
    held: list[asyncio.StreamWriter] = []

    async def accept_and_stay_silent(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        held.append(writer)

    server = await asyncio.start_server(accept_and_stay_silent, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        started = time.perf_counter()
        silent_dsn = f"postgresql+asyncpg://nobody@127.0.0.1:{port}/nothing"
        response = await _get_ready(create_app(settings_for(silent_dsn, test_redis_url)))
        elapsed = time.perf_counter() - started
    finally:
        for writer in held:
            writer.close()
        server.close()
        await server.wait_closed()

    _assert_down_without_leaks(response, capsys.readouterr().out, (str(port), "nobody"))
    assert elapsed < 5  # bounded by the 2 s readiness timeout, not the driver's


async def test_request_session_reaches_the_database(test_database_url: SecretStr) -> None:
    app = create_app(settings_for(test_database_url))

    @app.get("/probe/db")
    async def probe(session: Annotated[AsyncSession, Depends(get_db_session)]) -> dict[str, int]:
        return {"one": (await session.execute(select(1))).scalar_one()}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            response = await client.get("/probe/db")
    finally:
        await app.state.database.dispose()

    assert response.json() == {"one": 1}


async def test_shutdown_disposes_the_connection_pool(
    settings_for_placeholder: Callable[[], FastAPI], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lifespan releases the pool; building the app opened nothing."""
    disposed: list[bool] = []

    async def record(_: Database) -> None:
        disposed.append(True)

    monkeypatch.setattr(Database, "dispose", record)
    app = settings_for_placeholder()
    async with app.router.lifespan_context(app):
        assert disposed == []

    assert disposed == [True]


@pytest.fixture
def settings_for_placeholder() -> Callable[[], FastAPI]:
    def build() -> FastAPI:
        return create_app(settings_for("postgresql+asyncpg://placeholder@127.0.0.1:9/unused"))

    return build
