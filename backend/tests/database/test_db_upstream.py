"""Database connection failures on the request path — ADR 0011 D12; §9.3 (503
UPSTREAM_UNAVAILABLE), REQ-API-003, REQ-OBS-003.

When a request's database work cannot reach the database — refused, silent
past the 2 s connect timeout, login rejected, database missing, or the
connection lost mid-request — the request answers 503 UPSTREAM_UNAVAILABLE with
its request id and security headers, and nothing about the provider, host,
role, database or password reaches the body or the logs. Genuine SQL errors,
and failures the route raises itself, stay 500.
"""

from __future__ import annotations

import time
import uuid
from typing import Annotated, Any, cast

import pytest
from fastapi import APIRouter, Depends, FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import column, func, literal, select, table
from sqlalchemy.engine import make_url
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.deps import get_db_session
from app.core.request_context import REQUEST_ID_HEADER
from app.db.session import (
    Database,
    DatabaseUnavailableError,
    _connect_failing_closed,
    is_connection_failure,
)
from app.main import create_app
from tests.conftest import SilentServer
from tests.database.conftest import settings_for

TRACE = "d12-trace"
UNAVAILABLE = (
    "UPSTREAM_UNAVAILABLE",
    "The learning service is temporarily unavailable. Please try again shortly.",
)
INTERNAL = ("INTERNAL_ERROR", "Something went wrong on our side. Please try again.")
# Nothing that identifies the provider, the driver or the failure may reach the client.
PROVIDER_WORDS = ("postgres", "asyncpg", "sqlalchemy", "Error", "Traceback", "password")
# Module level: with postponed annotations FastAPI resolves a route's types in
# the module's globals, so a local alias would not be found.
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def _probe_app(database_url: str | SecretStr, *, admin_url: SecretStr | None = None) -> FastAPI:
    app = create_app(settings_for(database_url))
    probe = APIRouter()

    @probe.get("/probe/db/read")
    async def read(session: SessionDep) -> dict[str, int]:
        return {"one": (await session.execute(select(1))).scalar_one()}

    @probe.get("/probe/db/missing-table")
    async def missing_table(session: SessionDep) -> None:
        await session.execute(select(table("cx_no_such_table", column("id"))))

    @probe.get("/probe/db/division-by-zero")
    async def division(session: SessionDep) -> None:
        await session.execute(select(literal(1) / literal(0)))

    @probe.get("/probe/db/route-raises/{kind}")
    async def route_raises(kind: str, session: SessionDep) -> None:
        await session.execute(select(1))
        raise (OSError if kind == "os" else TimeoutError)("the route's own failure")

    @probe.get("/probe/db/terminated")
    async def terminated(session: SessionDep) -> dict[str, int]:
        pid = (await session.execute(select(func.pg_backend_pid()))).scalar_one()
        assert admin_url is not None
        admin = create_async_engine(admin_url.get_secret_value(), poolclass=NullPool)
        try:
            async with admin.connect() as other:
                await other.execute(select(func.pg_terminate_backend(pid)))
        finally:
            await admin.dispose()
        return {"one": (await session.execute(select(1))).scalar_one()}

    app.include_router(probe)
    return app


async def _get(app: FastAPI, path: str) -> Response:
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            return await client.get(path, headers={REQUEST_ID_HEADER: TRACE})
    finally:
        await app.state.redis.close()
        await app.state.database.dispose()


def _assert_envelope(response: Response, status: int, code_and_message: tuple[str, str]) -> None:
    assert response.status_code == status
    error = response.json()["error"]
    assert (error["code"], error["message"]) == code_and_message
    assert error["details"] == []
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER] == TRACE
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def _assert_unavailable(
    response: Response, logs: str, identifying: tuple[str, ...], secrets: tuple[str, ...] = ()
) -> None:
    """503, and neither the client nor the log sees the DSN, the provider or a secret."""
    _assert_envelope(response, 503, UNAVAILABLE)
    for word in (*PROVIDER_WORDS, *identifying, *secrets, "127.0.0.1"):
        assert word not in response.text
    assert '"event": "database_unavailable"' in logs
    for word in ("postgresql+asyncpg://", *secrets):
        assert word not in logs


def _real(test_database_url: SecretStr) -> tuple[str, str, int | None]:
    url = make_url(test_database_url.get_secret_value())
    return url.database or "", url.host or "", url.port


# ------------------------------------------------------------ answers 503


async def test_a_refused_connection_is_503(capsys: pytest.CaptureFixture[str]) -> None:
    """Port 9 on loopback has no listener."""
    started = time.perf_counter()
    response = await _get(
        _probe_app("postgresql+asyncpg://nobody@127.0.0.1:9/nothing"), "/probe/db/read"
    )
    elapsed = time.perf_counter() - started

    _assert_unavailable(response, capsys.readouterr().out, ("nobody", "nothing"))
    assert elapsed < 5  # bounded by the 2 s connect timeout


async def test_a_silent_server_is_503_after_the_connect_timeout(
    silent_server: SilentServer, capsys: pytest.CaptureFixture[str]
) -> None:
    """Accepts the connection and never answers: the 2 s timeout decides, not the 60 s default."""
    app = _probe_app(f"postgresql+asyncpg://nobody@127.0.0.1:{silent_server.port}/nothing")

    started = time.perf_counter()
    response = await _get(app, "/probe/db/read")
    elapsed = time.perf_counter() - started

    _assert_unavailable(
        response, capsys.readouterr().out, ("nobody", "nothing", str(silent_server.port))
    )
    assert 1.5 < elapsed < 5


async def test_a_rejected_login_is_503(
    test_database_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """A role that does not exist: refused under every authentication method, CI's
    trust authentication included, so the test never depends on a password check."""
    unknown_role = f"no_such_role_{uuid.uuid4().hex}"
    wrong_password = f"wrong-{uuid.uuid4().hex}"
    rejected = make_url(test_database_url.get_secret_value()).set(
        username=unknown_role, password=wrong_password
    )
    database, host, _ = _real(test_database_url)

    response = await _get(
        _probe_app(SecretStr(rejected.render_as_string(hide_password=False))), "/probe/db/read"
    )

    identifying = tuple(part for part in (unknown_role, database, host) if part)
    _assert_unavailable(response, capsys.readouterr().out, identifying, secrets=(wrong_password,))


async def test_a_missing_database_is_503(
    test_database_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = f"no_such_db_{uuid.uuid4().hex}"
    url = make_url(test_database_url.get_secret_value()).set(database=missing)

    response = await _get(
        _probe_app(SecretStr(url.render_as_string(hide_password=False))), "/probe/db/read"
    )

    _assert_unavailable(response, capsys.readouterr().out, (missing,), secrets=(missing,))


async def test_a_connection_lost_mid_request_is_503(
    test_database_url: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    """The session's backend is terminated between two statements of one request."""
    app = _probe_app(test_database_url, admin_url=test_database_url)

    response = await _get(app, "/probe/db/terminated")

    database, _, _ = _real(test_database_url)
    _assert_unavailable(response, capsys.readouterr().out, (database,) if database else ())


# ---------------------------------------------------------- stays 500


@pytest.mark.parametrize("path", ["/probe/db/missing-table", "/probe/db/division-by-zero"])
async def test_a_genuine_sql_error_stays_500(
    test_database_url: SecretStr, path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    response = await _get(_probe_app(test_database_url), path)

    _assert_envelope(response, 500, INTERNAL)
    for word in PROVIDER_WORDS:
        assert word not in response.text
    assert '"event": "database_unavailable"' not in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["os", "timeout"])
async def test_the_routes_own_failures_stay_500(test_database_url: SecretStr, kind: str) -> None:
    """Only database failures map to 503: an OSError or TimeoutError the route raises does not."""
    response = await _get(_probe_app(test_database_url), f"/probe/db/route-raises/{kind}")

    _assert_envelope(response, 500, INTERNAL)


async def test_a_healthy_database_still_answers(test_database_url: SecretStr) -> None:
    response = await _get(_probe_app(test_database_url), "/probe/db/read")

    assert (response.status_code, response.json()) == (200, {"one": 1})


# ------------------------------------------------------- the engine itself


async def test_the_engine_gives_up_after_the_connect_timeout(silent_server: SilentServer) -> None:
    database = Database(
        settings_for(f"postgresql+asyncpg://nobody@127.0.0.1:{silent_server.port}/x")
    )

    started = time.perf_counter()
    with pytest.raises(DatabaseUnavailableError) as excinfo:
        await database.ping()
    elapsed = time.perf_counter() - started
    await database.dispose()

    assert isinstance(excinfo.value.__cause__, TimeoutError)
    assert str(excinfo.value) == ""  # the driver's message stays on __cause__
    assert 1.5 < elapsed < 5


async def test_a_rejected_login_carries_a_sqlstate(test_database_url: SecretStr) -> None:
    rejected = make_url(test_database_url.get_secret_value()).set(
        username=f"no_such_role_{uuid.uuid4().hex}", password=f"wrong-{uuid.uuid4().hex}"
    )
    database = Database(settings_for(SecretStr(rejected.render_as_string(hide_password=False))))

    with pytest.raises(DatabaseUnavailableError) as excinfo:
        await database.ping()
    await database.dispose()

    assert isinstance(getattr(excinfo.value.__cause__, "sqlstate", None), str)


# --------------------------------------------------------- classification


def test_only_connection_failures_are_unavailable() -> None:
    lost = DBAPIError("select 1", None, Exception(), connection_invalidated=True)
    sql_error = ProgrammingError("select 1", None, Exception())
    other_dbapi = DBAPIError("select 1", None, Exception())

    assert is_connection_failure(DatabaseUnavailableError())
    assert is_connection_failure(lost)
    assert not is_connection_failure(sql_error)
    assert not is_connection_failure(other_dbapi)
    assert not is_connection_failure(OSError("the route's own"))
    assert not is_connection_failure(TimeoutError("the route's own"))


class _ServerRefusal(Exception):
    """Stands in for a driver error the server sent while connecting."""

    sqlstate = "28P01"


class _FailingDialect:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def connect(self, *_: object, **__: object) -> object:
        raise self.error


def _connect_with(error: Exception) -> None:
    _connect_failing_closed(cast(Dialect, _FailingDialect(error)), cast(Any, None), (), {})


@pytest.mark.parametrize(
    "error",
    [TimeoutError(), ConnectionRefusedError(), OSError("unreachable"), _ServerRefusal()],
    ids=["timeout", "refused", "unreachable", "server-refusal"],
)
def test_the_connect_hook_turns_reach_failures_into_unavailable(error: Exception) -> None:
    with pytest.raises(DatabaseUnavailableError) as excinfo:
        _connect_with(error)

    assert excinfo.value.__cause__ is error


def test_the_connect_hook_leaves_programming_errors_alone() -> None:
    """A TypeError from bad connect arguments is a defect, not an outage: it stays 500."""
    with pytest.raises(TypeError):
        _connect_with(TypeError("unexpected keyword argument"))
