"""``POST /api/v1/auth/logout`` — success, the refresh-token cases and races.
ADR 0011 (K1, REQ-SEC-006, "Refresh rotation and reuse"); Stage 7 decisions
S7-D7 to S7-D9, S7-D13.

Bearer failures, upstream failures and logs are in ``test_logout_failures.py``.
Races are made deterministic by holding the refresh token's row lock in the
test's own transaction while the requests queue behind it.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import jwt
import pytest
from fastapi import APIRouter, FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from redis import Redis as SyncRedis
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.identity import RefreshToken
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    SignedIn,
    bearer,
    execute,
    sign_in,
    stored_refresh_tokens,
    warm_database_pool,
)

LOGOUT = "/api/v1/auth/logout"
REFRESH = "/api/v1/auth/refresh"
PROBE = "/probe/protected"

_probe = APIRouter()


@_probe.get(PROBE)
async def protected(principal: CurrentPrincipal) -> dict[str, bool]:
    return {"authenticated": True}


@pytest.fixture
def probed(app: FastAPI) -> FastAPI:
    app.include_router(_probe)
    return app


@pytest.fixture
def client(probed: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(probed)


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _logout(client: AsyncClient, access: str, refresh: str) -> Response:
    return await client.post(LOGOUT, json={"refresh_token": refresh}, headers=bearer(access))


def _access(settings: Settings, token: str) -> TokenClaims:
    return TokenService(settings).verify(token, TokenType.ACCESS)


def _refresh(settings: Settings, token: str) -> TokenClaims:
    return TokenService(settings).verify(token, TokenType.REFRESH)


def _denied_ttl_ms(owned_redis: SecretStr, claims: TokenClaims) -> int:
    """The denylist entry's remaining time in ms; -2 if there is none."""
    with SyncRedis.from_url(owned_redis.get_secret_value(), socket_timeout=2) as redis:
        return int(redis.pttl(f"cx:deny:{claims.jti}"))


def _by_jti(rows: list[dict[str, Any]]) -> dict[uuid.UUID, dict[str, Any]]:
    return {row["jti"]: row for row in rows}


# ----------------------------------------------------------------- success


async def test_a_logout_is_204_with_no_body_and_ends_the_session(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
) -> None:
    access = _access(auth_settings, signed.access_token)
    refresh = _refresh(auth_settings, signed.refresh_token)

    response = await _logout(client, signed.access_token, signed.refresh_token)

    assert response.status_code == 204
    assert response.content == b""
    assert "WWW-Authenticate" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    remaining_ms = access.exp * 1000 - time.time_ns() // 1_000_000
    assert 0 < _denied_ttl_ms(owned_redis, access) <= remaining_ms + 50  # never beyond the token
    (row,) = await stored_refresh_tokens(database)
    assert (row["jti"], row["replaced_by"]) == (refresh.jti, None)
    assert row["revoked_at"] is not None


async def test_after_logout_the_session_is_over_everywhere(
    client: AsyncClient, signed: SignedIn
) -> None:
    await _logout(client, signed.access_token, signed.refresh_token)

    protected_call = await client.get(PROBE, headers=bearer(signed.access_token))
    second_logout = await _logout(client, signed.access_token, signed.refresh_token)
    refreshed = await client.post(REFRESH, json={"refresh_token": signed.refresh_token})

    for response in (protected_call, second_logout):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert refreshed.status_code == 401
    assert refreshed.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"


async def test_the_presented_token_and_every_successor_are_revoked(
    client: AsyncClient, signed: SignedIn, auth_settings: Settings, database: SecretStr
) -> None:
    second = (await client.post(REFRESH, json={"refresh_token": signed.refresh_token})).json()
    third = (
        await client.post(REFRESH, json={"refresh_token": second["data"]["refresh_token"]})
    ).json()["data"]
    before = _by_jti(await stored_refresh_tokens(database))
    r1 = _refresh(auth_settings, signed.refresh_token).jti
    r2 = _refresh(auth_settings, second["data"]["refresh_token"]).jti
    r3 = _refresh(auth_settings, third["refresh_token"]).jti

    response = await _logout(client, third["access_token"], second["data"]["refresh_token"])

    assert response.status_code == 204
    after = _by_jti(await stored_refresh_tokens(database))
    assert after[r1] == before[r1]  # before the presented token: untouched
    assert after[r2] == before[r2]  # already revoked by its rotation: kept as it was
    assert after[r3]["revoked_at"] is not None  # the live successor: revoked now
    assert after[r3]["replaced_by"] is None


async def test_with_an_expiry_already_reached_nothing_is_written_to_the_denylist(
    probed: FastAPI,
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    """S4-D1: a token at the end of its life needs no entry."""
    access = _access(auth_settings, signed.access_token)
    probed.state.denylist = AccessTokenDenylist(probed.state.redis, clock=lambda: access.exp * 1000)

    response = await _logout(client, signed.access_token, signed.refresh_token)

    assert response.status_code == 204
    assert _denied_ttl_ms(owned_redis, access) == -2  # no key


# ------------------------------------------------ the presented refresh token


def _forged_refresh(settings: Settings, **claims: Any) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {"iat": now, "exp": now + 3_600, "type": "refresh", **claims}
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm="HS256")


def _unusable_refresh(case: str, settings: Settings, signed: SignedIn) -> str:
    if case == "malformed":
        return "not-a-jwt"
    if case == "expired":  # issued 60 days ago, past its 30-day life
        issuer = TokenService(settings, clock=lambda: int(time.time()) - 5_184_000)
        return issuer.issue(signed.user_id, TokenType.REFRESH).token
    if case == "access-token":
        return signed.access_token
    # unknown-row: signed and current, but never stored
    return TokenService(settings).issue(signed.user_id, TokenType.REFRESH).token


@pytest.mark.parametrize("case", ["malformed", "expired", "access-token", "unknown-row"])
async def test_each_unusable_refresh_token_is_still_a_204(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    case: str,
) -> None:
    presented = _unusable_refresh(case, auth_settings, signed)
    before = await stored_refresh_tokens(database)

    response = await _logout(client, signed.access_token, presented)

    assert response.status_code == 204
    assert await stored_refresh_tokens(database) == before
    assert _denied_ttl_ms(owned_redis, _access(auth_settings, signed.access_token)) > 0


async def test_an_already_revoked_refresh_token_is_still_a_204(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
) -> None:
    await execute(database, update(RefreshToken).values(revoked_at=RefreshToken.issued_at))
    before = await stored_refresh_tokens(database)

    response = await _logout(client, signed.access_token, signed.refresh_token)

    assert response.status_code == 204
    assert await stored_refresh_tokens(database) == before  # already revoked: kept as it was
    assert _denied_ttl_ms(owned_redis, _access(auth_settings, signed.access_token)) > 0


@pytest.mark.parametrize("how", ["their-token", "their-row-my-sub"])
async def test_another_users_refresh_token_is_403_with_no_state_change(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    how: str,
) -> None:
    other = await sign_in(client, database, "someone.else@example.org")
    if how == "their-token":
        presented = other.refresh_token
    else:  # names me, but its jti is their row
        their_jti = _refresh(auth_settings, other.refresh_token).jti
        presented = _forged_refresh(auth_settings, sub=str(signed.user_id), jti=str(their_jti))
    before = await stored_refresh_tokens(database)

    response = await _logout(client, signed.access_token, presented)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_NOT_PERMITTED"
    assert "WWW-Authenticate" not in response.headers
    assert other.email not in response.text
    assert await stored_refresh_tokens(database) == before
    assert _denied_ttl_ms(owned_redis, _access(auth_settings, signed.access_token)) == -2


# ------------------------------------------------------------------- races


@pytest.fixture
async def row_lock(database: SecretStr) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(database.get_secret_value(), pool_size=2, hide_parameters=True)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _queued_behind_lock(
    lock_sessions: async_sessionmaker[AsyncSession],
    jti: uuid.UUID,
    *calls: Any,
) -> list[Response]:
    """Hold ``jti``'s row lock, queue ``calls`` behind it in order, then release."""
    async with lock_sessions() as holder:
        await AuthRepository(holder).lock_refresh_token(jti)
        tasks = []
        for call in calls:
            tasks.append(asyncio.create_task(call()))
            await asyncio.sleep(0.3)  # each is waiting on the lock before the next starts
        assert not any(task.done() for task in tasks)
        await holder.rollback()
    return list(await asyncio.gather(*tasks))


@pytest.fixture
async def racing(
    app_for: AppFactory, auth_settings: Settings, client_for: ClientFactory, database: SecretStr
) -> tuple[AsyncClient, SignedIn]:
    app = app_for(auth_settings.model_copy(update={"db_pool_size": 6}))
    client = client_for(app)
    signed = await sign_in(client, database, "Reader@Example.ORG")
    await warm_database_pool(app, 4)
    return client, signed


async def test_two_logouts_at_once_both_succeed_then_a_third_is_401(
    racing: tuple[AsyncClient, SignedIn],
    auth_settings: Settings,
    row_lock: async_sessionmaker[AsyncSession],
    database: SecretStr,
) -> None:
    """S7-D13: both pass the denylist check before either writes."""
    client, signed = racing
    jti = _refresh(auth_settings, signed.refresh_token).jti

    first, second = await _queued_behind_lock(
        row_lock,
        jti,
        lambda: _logout(client, signed.access_token, signed.refresh_token),
        lambda: _logout(client, signed.access_token, signed.refresh_token),
    )
    third = await _logout(client, signed.access_token, signed.refresh_token)

    assert (first.status_code, second.status_code) == (204, 204)
    assert third.status_code == 401
    assert third.headers["WWW-Authenticate"] == "Bearer"
    assert all(row["revoked_at"] is not None for row in await stored_refresh_tokens(database))


async def test_refresh_first_then_logout_revokes_the_new_successor(
    racing: tuple[AsyncClient, SignedIn],
    auth_settings: Settings,
    row_lock: async_sessionmaker[AsyncSession],
    database: SecretStr,
) -> None:
    client, signed = racing
    jti = _refresh(auth_settings, signed.refresh_token).jti

    refreshed, logged_out = await _queued_behind_lock(
        row_lock,
        jti,
        lambda: client.post(REFRESH, json={"refresh_token": signed.refresh_token}),
        lambda: _logout(client, signed.access_token, signed.refresh_token),
    )

    assert (refreshed.status_code, logged_out.status_code) == (200, 204)
    successor = _refresh(auth_settings, refreshed.json()["data"]["refresh_token"]).jti
    rows = _by_jti(await stored_refresh_tokens(database))
    assert rows[jti]["replaced_by"] == successor
    assert rows[successor]["revoked_at"] is not None  # logout saw it and revoked it


async def test_logout_first_then_refresh_is_refused(
    racing: tuple[AsyncClient, SignedIn],
    auth_settings: Settings,
    row_lock: async_sessionmaker[AsyncSession],
    database: SecretStr,
) -> None:
    client, signed = racing
    jti = _refresh(auth_settings, signed.refresh_token).jti

    logged_out, refreshed = await _queued_behind_lock(
        row_lock,
        jti,
        lambda: _logout(client, signed.access_token, signed.refresh_token),
        lambda: client.post(REFRESH, json={"refresh_token": signed.refresh_token}),
    )

    assert logged_out.status_code == 204
    assert refreshed.status_code == 401
    assert refreshed.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    (row,) = await stored_refresh_tokens(database)  # no successor was ever issued
    assert (row["revoked_at"] is not None, row["replaced_by"]) == (True, None)
