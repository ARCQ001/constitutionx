"""Fixtures for the authentication endpoints — Stage 5 decision S5-D12.

The real application runs over the suite's own PostgreSQL test database
(``TEST_DATABASE_URL``) and Redis database 15 (``TEST_REDIS_URL``). Both are
required: a missing one fails the tests, never skips them. Every test starts
and ends with an empty ``user`` table (a user's own rows cascade) and an empty
Redis database. A client's socket peer is set through ``ASGITransport``, never
through a header. Credentials here are synthetic and made at run time.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

import pytest
from alembic import command
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, insert, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool, QueuePool

from app.core.config import Settings
from app.core.passwords import PasswordHasher
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.main import create_app
from tests.database.conftest import (
    _refuse_foreign_database,
    alembic_config,
    settings_for,
    test_database_url,
)

__all__ = ["test_database_url"]  # re-exported as a fixture for this package

PEER = "203.0.113.10"
REFUSED_REDIS_URL = "redis://127.0.0.1:9/15"  # discard port: nothing listens


def password(length: int = 16) -> str:
    """A synthetic password of exactly ``length`` characters."""
    return ("pw" + secrets.token_hex(length))[:length]


@pytest.fixture(scope="session")
def auth_database_url(test_database_url: SecretStr) -> SecretStr:
    """The test database at the latest revision, migrated only if it is not already.

    The same foreign-database guard as ``migrated_url`` runs first; ``upgrade
    head`` then changes nothing on an up-to-date schema.
    """
    _refuse_foreign_database(test_database_url)
    command.upgrade(alembic_config(test_database_url), "head")
    return test_database_url


async def _run(url: SecretStr, statement: Any) -> list[dict[str, Any]]:
    engine = create_async_engine(url.get_secret_value(), poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            result = await connection.execute(statement)
            return [dict(row._mapping) for row in result] if result.returns_rows else []
    finally:
        await engine.dispose()


async def execute(url: SecretStr, statement: Any) -> list[dict[str, Any]]:
    """One statement on the test database, in its own committed transaction."""
    return await _run(url, statement)


async def stored_users(url: SecretStr) -> list[dict[str, Any]]:
    return await _run(url, select(User.__table__))


async def stored_refresh_tokens(url: SecretStr) -> list[dict[str, Any]]:
    return await _run(url, select(RefreshToken.__table__))


async def seed_account(
    url: SecretStr,
    *,
    email: str,
    password_hash: str,
    status: UserStatus | None = UserStatus.ACTIVE,
) -> uuid.UUID:
    """An account written straight to the database; ``status=None`` stores NULL."""
    rows = await _run(
        url,
        insert(User)
        .values(email=email, password_hash=password_hash, status=status, timezone_offset_minutes=0)
        .returning(User.id),
    )
    account_id: uuid.UUID = rows[0]["id"]
    return account_id


@pytest.fixture
async def database(auth_database_url: SecretStr) -> AsyncIterator[SecretStr]:
    """The test database with an empty ``user`` table, before and after the test."""
    await _run(auth_database_url, delete(User))
    yield auth_database_url
    await _run(auth_database_url, delete(User))


@pytest.fixture
def auth_settings(database: SecretStr, owned_redis: SecretStr) -> Settings:
    return settings_for(database, owned_redis)


AppFactory = Callable[[Settings], FastAPI]


@pytest.fixture
async def app_for() -> AsyncIterator[AppFactory]:
    """Builds apps and releases each one's Redis and database pools afterwards."""
    built: list[FastAPI] = []

    def build(settings: Settings) -> FastAPI:
        app = create_app(settings)
        built.append(app)
        return app

    yield build
    for app in built:
        await app.state.redis.close()
        await app.state.database.dispose()


@pytest.fixture
def app(app_for: AppFactory, auth_settings: Settings) -> FastAPI:
    return app_for(auth_settings)


ClientFactory = Callable[..., AsyncClient]


@pytest.fixture
async def client_for() -> AsyncIterator[ClientFactory]:
    opened: list[AsyncClient] = []

    def build(app: FastAPI, peer: str = PEER) -> AsyncClient:
        transport = ASGITransport(app=app, client=(peer, 50_000))
        client = AsyncClient(transport=transport, base_url="http://test")
        opened.append(client)
        return client

    yield build
    for client in opened:
        await client.aclose()


@pytest.fixture
def client(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(app)


class CountingHasher(PasswordHasher):
    """The real hasher, counting its hashes and verifications.

    ``verify_dummy`` verifies through ``verify``, so an unknown email's dummy
    check is counted exactly like a real one.
    """

    def __init__(self) -> None:
        super().__init__()
        self.hash_calls = 0
        self.verify_calls = 0

    async def hash(self, password: str) -> str:
        self.hash_calls += 1
        return await super().hash(password)

    async def verify(self, stored_hash: str, password: str) -> bool:
        self.verify_calls += 1
        return await super().verify(stored_hash, password)


@pytest.fixture
def hasher(app: FastAPI) -> CountingHasher:
    counting = CountingHasher()
    app.state.password_hasher = counting
    return counting


# ------------------------------------------------------------- signed in


@dataclass(frozen=True)
class SignedIn:
    """A session started through the real login endpoint."""

    user_id: uuid.UUID
    email: str
    refresh_token: str = field(repr=False)  # credentials: never in a repr
    access_token: str = field(repr=False)


LOGIN_USER_AGENT = "ConstitutionX/1.0 (sign-in)"


async def sign_in(client: AsyncClient, database: SecretStr, email: str) -> SignedIn:
    """Seed an active account and log in to it through ``POST /auth/login``."""
    secret = password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": secret},
        headers={"User-Agent": LOGIN_USER_AGENT},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    return SignedIn(user_id, email, data["refresh_token"], data["access_token"])


def bearer(token: str) -> dict[str, str]:
    """An ``Authorization`` header carrying ``token`` as a Bearer credential."""
    return {"Authorization": f"Bearer {token}"}


async def warm_database_pool(app: FastAPI, connections: int) -> None:
    """Open ``connections`` of the app's pooled database connections one at a
    time, prove each usable, and hand them back to the pool.

    Keeps cold connection set-up out of a concurrency test's timing: under
    coverage tracing on a slow machine, many set-ups at once can outlast the
    2 s connect timeout (ADR 0011, D12). Nothing is written.
    """
    engine: AsyncEngine = app.state.database.engine
    async with AsyncExitStack() as held:  # held together, so each is a new connection
        for _ in range(connections):
            connection = await held.enter_async_context(engine.connect())
            assert (await connection.execute(text("SELECT 1"))).scalar_one() == 1
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    assert pool.checkedin() >= connections
