"""Shared test fixtures.

Tests build ``Settings`` explicitly rather than reading a ``.env``, so a
developer machine's environment can never change a test outcome.
"""

from __future__ import annotations

import asyncio
import secrets
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any, Literal, NoReturn
from urllib.parse import urlsplit

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis import Redis as SyncRedis
from redis.exceptions import RedisError

from app.core.config import Environment, LogLevel, Settings
from app.core.deps import get_readiness_registry
from app.core.readiness import ReadinessRegistry
from app.main import create_app

TEST_BASE_PATH = "/api/v1"

# A well-formed DSN that is never connected to: building the app opens no
# connection, and tests that need a real database use TEST_DATABASE_URL
# (tests/database/). Port 9 is the discard port.
PLACEHOLDER_DSN = "postgresql+asyncpg://placeholder@127.0.0.1:9/unused"

# The Redis equivalent: well formed, no password, never connected to. Tests
# that need a real Redis use TEST_REDIS_URL.
PLACEHOLDER_REDIS_URL = "redis://127.0.0.1:9/0"

# Settings otherwise reads backend/.env, which holds a developer's real secrets:
# a value there could change a test outcome or be rendered into a failure
# message. ``_env_file`` is a pydantic-settings argument that mypy's view of the
# ``Settings`` signature omits; passing it through this mapping keeps strict
# typing without a suppression.
NO_ENV_FILE: dict[str, Any] = {"_env_file": None}

# The token, identifier-hash and rate-limit settings every test Settings needs
# (ADR 0011). The secrets are synthetic, made up for this test run, and never
# printed.
AUTH_TEST_SETTINGS: dict[str, Any] = {
    "jwt_secret": SecretStr(secrets.token_urlsafe(48)),
    "jwt_access_ttl_seconds": 900,
    "jwt_refresh_ttl_seconds": 2_592_000,
    "identifier_hash_secret": SecretStr(secrets.token_urlsafe(48)),
    "rate_limit_enabled": True,
}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env=Environment.DEVELOPMENT,
        log_level=LogLevel.INFO,
        api_base_path=TEST_BASE_PATH,
        database_url=PLACEHOLDER_DSN,
        db_pool_size=1,
        db_max_overflow=0,
        redis_url=SecretStr(PLACEHOLDER_REDIS_URL),
        **AUTH_TEST_SETTINGS,
        **NO_ENV_FILE,
    )


@pytest.fixture
def readiness_registry() -> ReadinessRegistry:
    """An empty registry, isolated per test. Never the process-wide one."""
    return ReadinessRegistry()


@pytest.fixture
async def client(
    settings: Settings, readiness_registry: ReadinessRegistry
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.dependency_overrides[get_readiness_registry] = lambda: readiness_registry
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


# ---------------------------------------------------------------- Redis (D16)
#
# Redis tests use a logical database the suite owns (ADR 0011, D16), read from
# TEST_REDIS_URL — never REDIS_URL. The URL carries a password: it is never
# printed, never asserted on, and never used as a test id. The fixtures hand it
# out as a SecretStr, because a failing test's report shows its arguments.
# A missing or unusable TEST_REDIS_URL fails the tests; none is skipped
# (REQ-CI-002).

#: Marks a Redis logical database as this suite's own.
REDIS_OWNERSHIP_MARKER = "cx:test-suite-owned"


class _TestRedisSettings(BaseSettings):
    """``TEST_REDIS_URL``, and ``REDIS_URL`` only to make sure the two differ."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    test_redis_url: SecretStr | None = None
    redis_url: SecretStr | None = None


def redis_endpoint(url: str) -> tuple[str | None, int, int | None]:
    """``(host, port, logical database)`` of a Redis URL; the database is None if unnamed."""
    parts = urlsplit(url)
    database = parts.path.lstrip("/")
    return parts.hostname, parts.port or 6379, int(database) if database.isdigit() else None


def redis_ownership(key_count: int, marked: bool) -> Literal["owned", "claim", "refuse"]:
    """Whether the suite may use, may claim, or must refuse a Redis logical database."""
    if marked:
        return "owned"
    return "claim" if key_count == 0 else "refuse"


def _refuse(reason: str) -> NoReturn:
    pytest.fail(f"TEST_REDIS_URL {reason} See docs/adr/0011 (D16).", pytrace=False)


def _claim_redis_database(url: str) -> None:
    """Use an owned database, claim an empty one, refuse anything else."""
    connection = SyncRedis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    try:
        try:
            key_count = int(connection.dbsize())
            marked = bool(connection.exists(REDIS_OWNERSHIP_MARKER))
        except RedisError as exc:
            _refuse(f"is not reachable ({type(exc).__name__}); start Redis.")
        verdict = redis_ownership(key_count, marked)
        if verdict == "refuse":
            _refuse(
                f"points at a Redis database this suite does not own ({key_count} key(s), "
                "no ownership marker). Refusing to empty it."
            )
        elif verdict == "claim":
            connection.set(REDIS_OWNERSHIP_MARKER, "1")
    finally:
        connection.close()


def _empty_owned_database(url: str) -> None:
    """Empty the suite's own database, keeping the ownership marker."""
    connection = SyncRedis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    try:
        connection.flushdb()
        connection.set(REDIS_OWNERSHIP_MARKER, "1")
    finally:
        connection.close()


@pytest.fixture(scope="session")
def test_redis_url() -> SecretStr:
    """The suite's own Redis logical database. Fails, never skips, when unusable."""
    configured = _TestRedisSettings()
    if configured.test_redis_url is None:
        pytest.fail(
            "TEST_REDIS_URL is not set. Redis tests fail rather than skip (REQ-CI-002). "
            "See docs/adr/0011 for the local Redis setup.",
            pytrace=False,
        )
    url = configured.test_redis_url.get_secret_value()
    endpoint = redis_endpoint(url)
    if urlsplit(url).scheme not in {"redis", "rediss"}:
        _refuse("must be a redis:// or rediss:// URL.")
    if endpoint[2] is None:
        _refuse("must name its logical database explicitly (database 15).")
    if (
        configured.redis_url is not None
        and redis_endpoint(configured.redis_url.get_secret_value()) == endpoint
    ):
        _refuse("points at the database REDIS_URL uses. Refusing to empty it.")
    _claim_redis_database(url)
    return configured.test_redis_url


@pytest.fixture
def owned_redis(test_redis_url: SecretStr) -> Iterator[SecretStr]:
    """The suite's Redis database, emptied before and after the test."""
    _empty_owned_database(test_redis_url.get_secret_value())
    yield test_redis_url
    _empty_owned_database(test_redis_url.get_secret_value())


def rejected_redis_url(test_redis_url: SecretStr) -> tuple[str, str, str]:
    """``(url, user, password)`` for a user that does not exist on the test server.

    Refused whether or not the server requires a password (CI's isolated service
    does not), so a test never depends on one being set. The real password is
    not part of the result; the user and password are made up at run time.
    """
    real = urlsplit(test_redis_url.get_secret_value())
    user = f"no_such_user_{uuid.uuid4().hex}"
    password = f"wrong-{uuid.uuid4().hex}"
    return f"redis://{user}:{password}@{real.hostname}:{real.port}{real.path}", user, password


# ------------------------------------------------------- a hung upstream


@dataclass
class SilentServer:
    """A TCP server that accepts connections and never answers."""

    port: int
    accepted: list[asyncio.StreamWriter]


@pytest.fixture
async def silent_server() -> AsyncIterator[SilentServer]:
    held: list[asyncio.StreamWriter] = []

    async def accept_and_stay_silent(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        held.append(writer)

    server = await asyncio.start_server(accept_and_stay_silent, "127.0.0.1", 0)
    try:
        yield SilentServer(port=server.sockets[0].getsockname()[1], accepted=held)
    finally:
        for writer in held:
            writer.close()
        server.close()
        await server.wait_closed()
