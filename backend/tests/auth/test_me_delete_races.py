"""``DELETE /api/v1/auth/me`` — races. ADR 0011 (D5, D7, "Refresh rotation and
reuse"); Stage 8 decisions S8-D4, S8-D7, S8-D10, S8-D11, S8-D16.

Deterministic, never timed: the test holds a row lock in its own transaction
and starts each request only once PostgreSQL's live ``pg_stat_activity`` shows
the one before it waiting on a lock; released, PostgreSQL grants the waiters in
order. A race inside the password check uses a gated hasher: the real Argon2
verification runs, then the request is held, before it reports, until the test
releases it.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from redis import Redis as SyncRedis
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings
from app.core.passwords import PasswordHasher
from app.core.tokens import TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    CountingHasher,
    bearer,
    execute,
    password,
    seed_account,
    warm_database_pool,
)

ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"


@dataclass(frozen=True)
class Member:
    """An active account, signed in through the real login endpoint."""

    user_id: uuid.UUID
    email: str
    secret: str = field(repr=False)
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


async def _login(client: AsyncClient, email: str, secret: str) -> dict[str, Any]:
    response = await client.post(LOGIN, json={"email": email, "password": secret})
    assert response.status_code == 200
    data: dict[str, Any] = response.json()["data"]
    return data


@pytest.fixture
async def racing(
    app_for: AppFactory, auth_settings: Settings, client_for: ClientFactory, database: SecretStr
) -> tuple[FastAPI, AsyncClient, Member]:
    """An app with room for the requests of a race, and one signed-in account."""
    app = app_for(auth_settings.model_copy(update={"db_pool_size": 8}))
    client = client_for(app)
    email, secret = "Racer@Example.ORG", password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    tokens = await _login(client, email, secret)
    await warm_database_pool(app, 6)
    return (
        app,
        client,
        Member(user_id, email, secret, tokens["access_token"], tokens["refresh_token"]),
    )


@pytest.fixture
async def locks(database: SecretStr) -> AsyncIterator[AsyncEngine]:
    """The test's own connections: one holds a row lock, another watches the waiters."""
    engine = create_async_engine(database.get_secret_value(), pool_size=2, hide_parameters=True)
    try:
        yield engine
    finally:
        await engine.dispose()


async def _until_waiting(engine: AsyncEngine, count: int) -> None:
    """Return once ``count`` statements of this database wait on a lock.

    ``pg_stat_activity`` is PostgreSQL's live view, so the condition is the
    actual lock state, polled; the deadline only bounds a failure.
    """
    deadline = time.monotonic() + 10
    query = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with engine.connect() as observer:
        while int(await observer.scalar(query) or 0) < count:
            assert time.monotonic() < deadline, "the request never waited on the lock"
            await asyncio.sleep(0.01)


class GatedHasher(PasswordHasher):
    """The real hasher. Its next verification runs, then waits to report its
    answer until ``release`` is set; ``entered`` says it has got that far."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self._armed = True

    async def verify(self, stored_hash: str, password: str) -> bool:
        verified = await super().verify(stored_hash, password)
        if self._armed:
            self._armed = False
            self.entered.set()
            await self.release.wait()
        return verified


async def _delete(client: AsyncClient, token: str, secret: str) -> Response:
    return await client.request("DELETE", ME, json={"password": secret}, headers=bearer(token))


async def _row(database: SecretStr, user_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await execute(database, select(User.__table__).where(User.id == user_id))
    return row


async def _tokens(database: SecretStr, user_id: uuid.UUID) -> dict[uuid.UUID, dict[str, Any]]:
    rows = await execute(
        database, select(RefreshToken.__table__).where(RefreshToken.user_id == user_id)
    )
    return {row["jti"]: row for row in rows}


def _jti(settings: Settings, token: str, kind: TokenType) -> uuid.UUID:
    return TokenService(settings).verify(token, kind).jti


def _denied(owned_redis: SecretStr, jti: uuid.UUID) -> bool:
    with SyncRedis.from_url(owned_redis.get_secret_value(), socket_timeout=2) as redis:
        return bool(redis.exists(f"cx:deny:{jti}"))


def _assert_session_expired(response: Response, *, limited: bool) -> None:
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert ("X-RateLimit-Limit" in response.headers) is limited  # did the limit run?


def _receipt_times(response: Response) -> tuple[str, str]:
    data = response.json()["data"]
    return data["deletion_requested_at"], data["purge_after"]


def _stored_times(row: dict[str, Any]) -> tuple[str, str]:
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    return row["deletion_requested_at"].strftime(stamp), row["purge_after"].strftime(stamp)


# ------------------------------------------------- deletion and deletion


async def test_two_deletion_requests_at_once_exactly_one_succeeds(
    racing: tuple[FastAPI, AsyncClient, Member],
    locks: AsyncEngine,
    database: SecretStr,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    """S8-D11: the second waits on the first's row lock, then matches nothing."""
    app, client, member = racing
    counting = CountingHasher()
    app.state.password_hasher = counting
    second = await _login(client, member.email, member.secret)
    verifications = counting.verify_calls
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == member.user_id).with_for_update())
        first = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 1)
        later = asyncio.create_task(_delete(client, second["access_token"], member.secret))
        await _until_waiting(locks, 2)
        await transaction.rollback()

        won, lost = await asyncio.gather(first, later)

    assert won.status_code == 202
    _assert_session_expired(lost, limited=True)  # it counted, verified, then found nothing
    assert counting.verify_calls == verifications + 2
    assert _stored_times(await _row(database, member.user_id)) == _receipt_times(won)
    assert _denied(owned_redis, _jti(auth_settings, member.access_token, TokenType.ACCESS))
    assert not _denied(owned_redis, _jti(auth_settings, second["access_token"], TokenType.ACCESS))


async def test_a_deletion_completed_while_another_verifies_its_password_wins(
    racing: tuple[FastAPI, AsyncClient, Member], database: SecretStr
) -> None:
    app, client, member = racing
    second = await _login(client, member.email, member.secret)
    gated = GatedHasher()
    app.state.password_hasher = gated
    held = asyncio.create_task(_delete(client, member.access_token, member.secret))
    await asyncio.wait_for(gated.entered.wait(), timeout=10)

    completed = await _delete(client, second["access_token"], member.secret)
    gated.release.set()
    late = await held

    assert completed.status_code == 202
    _assert_session_expired(late, limited=True)
    assert _stored_times(await _row(database, member.user_id)) == _receipt_times(completed)


async def test_an_account_disabled_while_its_password_is_verified_is_left_alone(
    racing: tuple[FastAPI, AsyncClient, Member],
    database: SecretStr,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    """The conditional update is the gate: the account changed after authentication."""
    app, client, member = racing
    gated = GatedHasher()
    app.state.password_hasher = gated
    held = asyncio.create_task(_delete(client, member.access_token, member.secret))
    await asyncio.wait_for(gated.entered.wait(), timeout=10)

    await execute(
        database, update(User).where(User.id == member.user_id).values(status=UserStatus.DISABLED)
    )
    gated.release.set()
    response = await held

    _assert_session_expired(response, limited=True)
    row = await _row(database, member.user_id)
    assert (row["status"], row["deletion_requested_at"], row["purge_after"]) == (
        UserStatus.DISABLED,
        None,
        None,
    )
    assert all(
        token["revoked_at"] is None for token in (await _tokens(database, member.user_id)).values()
    )
    assert not _denied(owned_redis, _jti(auth_settings, member.access_token, TokenType.ACCESS))


# ---------------------------------------------------- deletion and PATCH


async def test_a_patch_queued_behind_a_deletion_request_writes_nothing(
    racing: tuple[FastAPI, AsyncClient, Member], locks: AsyncEngine, database: SecretStr
) -> None:
    """S8-D4: the update matches only an account still active."""
    _, client, member = racing
    other_device = await _login(client, member.email, member.secret)
    before = await _row(database, member.user_id)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == member.user_id).with_for_update())
        deletion = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 1)
        patch = asyncio.create_task(
            client.patch(
                ME, json={"display_name": "Late"}, headers=bearer(other_device["access_token"])
            )
        )
        await _until_waiting(locks, 2)
        await transaction.rollback()

        deleted, patched = await asyncio.gather(deletion, patch)

    assert deleted.status_code == 202
    _assert_session_expired(patched, limited=False)
    after = await _row(database, member.user_id)
    assert after["status"] is UserStatus.DELETION_REQUESTED
    assert after["display_name"] == before["display_name"]


async def test_a_deletion_request_queued_behind_a_patch_keeps_the_patch(
    racing: tuple[FastAPI, AsyncClient, Member], locks: AsyncEngine, database: SecretStr
) -> None:
    _, client, member = racing
    other_device = await _login(client, member.email, member.secret)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == member.user_id).with_for_update())
        patch = asyncio.create_task(
            client.patch(
                ME, json={"display_name": "Kept"}, headers=bearer(other_device["access_token"])
            )
        )
        await _until_waiting(locks, 1)
        deletion = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 2)
        await transaction.rollback()

        patched, deleted = await asyncio.gather(patch, deletion)

    assert (patched.status_code, deleted.status_code) == (200, 202)
    after = await _row(database, member.user_id)
    assert (after["display_name"], after["status"]) == ("Kept", UserStatus.DELETION_REQUESTED)


# -------------------------------------------------- deletion and refresh


async def test_a_refresh_that_wins_its_token_row_leaves_an_unusable_successor(
    racing: tuple[FastAPI, AsyncClient, Member],
    locks: AsyncEngine,
    database: SecretStr,
    auth_settings: Settings,
) -> None:
    """S8-D10, accepted: the successor row stays live, but nothing can use it (D5)."""
    _, client, member = racing
    jti = _jti(auth_settings, member.refresh_token, TokenType.REFRESH)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(
            select(RefreshToken.id).where(RefreshToken.jti == jti).with_for_update()
        )
        refresh = asyncio.create_task(
            client.post(REFRESH, json={"refresh_token": member.refresh_token})
        )
        await _until_waiting(locks, 1)
        deletion = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 2)  # its revocation waits on the same token row
        await transaction.rollback()

        refreshed, deleted = await asyncio.gather(refresh, deletion)

    assert (refreshed.status_code, deleted.status_code) == (200, 202)
    successor = refreshed.json()["data"]
    successor_jti = _jti(auth_settings, successor["refresh_token"], TokenType.REFRESH)
    tokens = await _tokens(database, member.user_id)
    assert tokens[jti]["replaced_by"] == successor_jti  # rotated before the revocation saw it
    assert tokens[successor_jti]["revoked_at"] is None  # the accepted residual
    again = await client.post(REFRESH, json={"refresh_token": successor["refresh_token"]})
    assert again.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    _assert_session_expired(
        await client.get(ME, headers=bearer(successor["access_token"])), limited=False
    )


async def test_a_deletion_request_that_wins_the_token_row_refuses_the_refresh(
    racing: tuple[FastAPI, AsyncClient, Member],
    locks: AsyncEngine,
    database: SecretStr,
    auth_settings: Settings,
) -> None:
    _, client, member = racing
    jti = _jti(auth_settings, member.refresh_token, TokenType.REFRESH)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(
            select(RefreshToken.id).where(RefreshToken.jti == jti).with_for_update()
        )
        deletion = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 1)
        refresh = asyncio.create_task(
            client.post(REFRESH, json={"refresh_token": member.refresh_token})
        )
        await _until_waiting(locks, 2)
        await transaction.rollback()

        deleted, refreshed = await asyncio.gather(deletion, refresh)

    assert deleted.status_code == 202
    assert refreshed.status_code == 401
    assert refreshed.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"  # revoked, no successor
    ((only, row),) = (await _tokens(database, member.user_id)).items()
    assert only == jti
    assert row["revoked_at"] == (await _row(database, member.user_id))["deletion_requested_at"]
    assert row["replaced_by"] is None


# ------------------------------------------- deletion and logout, sign-in


async def test_a_logout_and_a_deletion_request_at_once_both_succeed(
    racing: tuple[FastAPI, AsyncClient, Member],
    locks: AsyncEngine,
    database: SecretStr,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    _, client, member = racing
    other_device = await _login(client, member.email, member.secret)
    jti = _jti(auth_settings, member.refresh_token, TokenType.REFRESH)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(
            select(RefreshToken.id).where(RefreshToken.jti == jti).with_for_update()
        )
        logout = asyncio.create_task(
            client.post(
                "/api/v1/auth/logout",
                json={"refresh_token": member.refresh_token},
                headers=bearer(member.access_token),
            )
        )
        await _until_waiting(locks, 1)
        deletion = asyncio.create_task(_delete(client, other_device["access_token"], member.secret))
        await _until_waiting(locks, 2)
        await transaction.rollback()

        logged_out, deleted = await asyncio.gather(logout, deletion)

    assert (logged_out.status_code, deleted.status_code) == (204, 202)
    assert all(
        t["revoked_at"] is not None for t in (await _tokens(database, member.user_id)).values()
    )
    for token in (member.access_token, other_device["access_token"]):
        assert _denied(owned_redis, _jti(auth_settings, token, TokenType.ACCESS))
    assert (await _row(database, member.user_id))["status"] is UserStatus.DELETION_REQUESTED


async def test_a_sign_in_racing_a_deletion_request_gets_tokens_that_never_work(
    racing: tuple[FastAPI, AsyncClient, Member],
    locks: AsyncEngine,
    database: SecretStr,
    auth_settings: Settings,
) -> None:
    """S8-D16, accepted: the sign-in found the account active and commits after
    the deletion request; its refresh row stays live, but nothing can use it."""
    _, client, member = racing
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == member.user_id).with_for_update())
        deletion = asyncio.create_task(_delete(client, member.access_token, member.secret))
        await _until_waiting(locks, 1)
        sign_in = asyncio.create_task(
            client.post(LOGIN, json={"email": member.email, "password": member.secret})
        )
        await _until_waiting(locks, 2)  # its writes wait on the same account row
        await transaction.rollback()

        deleted, signed_in = await asyncio.gather(deletion, sign_in)

    assert (deleted.status_code, signed_in.status_code) == (202, 200)
    tokens = signed_in.json()["data"]
    late_jti = _jti(auth_settings, tokens["refresh_token"], TokenType.REFRESH)
    assert (await _tokens(database, member.user_id))[late_jti]["revoked_at"] is None  # residual
    assert (await _row(database, member.user_id))["status"] is UserStatus.DELETION_REQUESTED
    _assert_session_expired(
        await client.get(ME, headers=bearer(tokens["access_token"])), limited=False
    )
    refused = await client.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})
    assert refused.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
