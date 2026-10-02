"""``POST /api/v1/auth/logout`` — bearer failures, upstream failures and logs.
ADR 0011 (C8, K2, D5, B12, D12); Stage 7 decisions S7-D3, S7-D4, S7-D8, S7-D12,
S7-D14.

Every bearer 401 carries exactly ``WWW-Authenticate: Bearer``; no 400, 403,
500 or 503 does. A refused or failed logout changes nothing, except the one
approved residual risk: a commit that fails after the denylist write.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from typing import Any

import jwt
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from redis import Redis as SyncRedis
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    SignedIn,
    bearer,
    execute,
    sign_in,
    stored_refresh_tokens,
)
from tests.database.conftest import settings_for

LOGOUT = "/api/v1/auth/logout"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _logout(client: AsyncClient, headers: Any, refresh: str) -> Response:
    return await client.post(LOGOUT, json={"refresh_token": refresh}, headers=headers)


def _access(settings: Settings, token: str) -> TokenClaims:
    return TokenService(settings).verify(token, TokenType.ACCESS)


def _denied(owned_redis: SecretStr, claims: TokenClaims) -> bool:
    with SyncRedis.from_url(owned_redis.get_secret_value(), socket_timeout=2) as redis:
        return bool(redis.exists(f"cx:deny:{claims.jti}"))


def _assert_bearer_401(response: Response, code: str) -> None:
    assert response.status_code == 401
    assert response.json()["error"]["code"] == code
    assert response.headers["WWW-Authenticate"] == "Bearer"  # exactly (S7-D12)


def _assert_no_challenge(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "WWW-Authenticate" not in response.headers


# ------------------------------------------------------- bearer refusals


def _bad_signature(settings: Settings, signed: SignedIn) -> str:
    now = int(time.time())
    claims = {
        "sub": str(signed.user_id),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 600,
        "type": "access",
    }
    return jwt.encode(claims, secrets.token_urlsafe(48), algorithm="HS256")


@pytest.mark.parametrize(
    ("headers", "code"),
    [
        (lambda s, i: {"Authorization": "Bearer " + _bad_signature(s, i)}, "AUTH_TOKEN_INVALID"),
        (
            lambda s, i: bearer(
                TokenService(s, clock=lambda: int(time.time()) - 3_600)
                .issue(i.user_id, TokenType.ACCESS)
                .token
            ),
            "AUTH_SESSION_EXPIRED",
        ),
        (lambda _s, i: bearer(i.refresh_token), "AUTH_TOKEN_INVALID"),
        (lambda _s, _i: {"Authorization": "Bearer"}, "AUTH_TOKEN_INVALID"),
        (lambda _s, i: {"Authorization": f"Basic {i.access_token}"}, "AUTH_TOKEN_INVALID"),
        (
            lambda _s, i: [("Authorization", f"Bearer {i.access_token}")] * 2,
            "AUTH_TOKEN_INVALID",
        ),
        (lambda _s, _i: {}, "AUTH_TOKEN_INVALID"),
    ],
    ids=[
        "bad-signature",
        "expired",
        "refresh-as-access",
        "malformed",
        "wrong-scheme",
        "duplicate-header",
        "missing",
    ],
)
async def test_a_bearer_refusal_changes_nothing(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    headers: Any,
    code: str,
) -> None:
    before = await stored_refresh_tokens(database)

    response = await _logout(client, headers(auth_settings, signed), signed.refresh_token)

    _assert_bearer_401(response, code)
    assert await stored_refresh_tokens(database) == before
    assert not _denied(owned_redis, _access(auth_settings, signed.access_token))


async def test_an_already_denylisted_access_token_is_401(
    app: FastAPI,
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
) -> None:
    await AccessTokenDenylist(app.state.redis).revoke(_access(auth_settings, signed.access_token))
    before = await stored_refresh_tokens(database)

    response = await _logout(client, bearer(signed.access_token), signed.refresh_token)

    _assert_bearer_401(response, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before


@pytest.mark.parametrize("status", [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED])
async def test_an_account_that_is_not_active_cannot_log_out(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    status: UserStatus,
) -> None:
    """S7-D14 (D5): every authenticated request needs an active account."""
    await execute(database, update(User).values(status=status))
    before = await stored_refresh_tokens(database)

    response = await _logout(client, bearer(signed.access_token), signed.refresh_token)

    _assert_bearer_401(response, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before
    assert not _denied(owned_redis, _access(auth_settings, signed.access_token))


async def test_a_bad_bearer_with_a_bad_body_is_401_not_400(client: AsyncClient) -> None:
    """S7-D4."""
    response = await client.post(LOGOUT, json={"unexpected": 1}, headers={"Authorization": "x"})

    _assert_bearer_401(response, "AUTH_TOKEN_INVALID")


async def test_a_bad_body_with_a_good_bearer_is_400_without_a_challenge(
    client: AsyncClient, signed: SignedIn
) -> None:
    response = await client.post(
        LOGOUT, json={"refresh_token": ""}, headers=bearer(signed.access_token)
    )

    _assert_no_challenge(response, 400, "VALIDATION_FAILED")


# ---------------------------------------------------------------- Redis


async def test_redis_failing_the_denylist_check_is_503_before_the_database(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked_up: list[object] = []

    async def spy(*args: object) -> None:
        looked_up.append(args)

    before = await stored_refresh_tokens(database)
    monkeypatch.setattr(AuthRepository, "find_user_by_id", spy)
    app = app_for(settings_for(database, REFUSED_REDIS_URL))

    response = await _logout(client_for(app), bearer(signed.access_token), signed.refresh_token)

    _assert_no_challenge(response, 503, "UPSTREAM_UNAVAILABLE")
    assert looked_up == []
    assert await stored_refresh_tokens(database) == before


async def test_redis_failing_the_denylist_write_is_503_and_rolls_back(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S7-D8: the write fails through RedisClient.run; the revocation is undone."""

    async def failing_write(self: AccessTokenDenylist, claims: TokenClaims) -> None:
        async def refused(client: Redis) -> None:
            raise RedisError("write refused")

        await self._redis.run(refused)

    monkeypatch.setattr(AccessTokenDenylist, "revoke", failing_write)
    before = await stored_refresh_tokens(database)

    response = await _logout(client, bearer(signed.access_token), signed.refresh_token)

    _assert_no_challenge(response, 503, "UPSTREAM_UNAVAILABLE")
    assert await stored_refresh_tokens(database) == before  # rolled back
    assert not _denied(owned_redis, _access(auth_settings, signed.access_token))


# ------------------------------------------------------------- database


async def test_postgresql_out_of_reach_is_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    owned_redis: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = app_for(settings_for(REFUSED_DSN, owned_redis))
    access = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token
    refresh = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.REFRESH).token

    response = await _logout(client_for(app), bearer(access), refresh)

    _assert_no_challenge(response, 503, "UPSTREAM_UNAVAILABLE")
    for detail in ("postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text
    assert "nobody-here" not in capsys.readouterr().out


async def test_a_failed_commit_is_500_with_the_approved_residual_risk(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S7-D8: the denylist was written before the commit failed, so the access
    token stays denylisted while the refresh family is left live."""

    async def failing_commit(_: AsyncSession) -> None:
        raise RuntimeError("commit failed")

    before = await stored_refresh_tokens(database)
    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    response = await _logout(client, bearer(signed.access_token), signed.refresh_token)

    _assert_no_challenge(response, 500, "INTERNAL_ERROR")
    assert await stored_refresh_tokens(database) == before
    assert _denied(owned_redis, _access(auth_settings, signed.access_token))


# ----------------------------------------------------------------- logs


async def test_the_logs_carry_no_token_email_jti_user_id_or_header(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    access = _access(auth_settings, signed.access_token)
    refresh = TokenService(auth_settings).verify(signed.refresh_token, TokenType.REFRESH)
    capsys.readouterr()

    await _logout(client, bearer(signed.access_token), signed.refresh_token)
    await _logout(client, bearer(signed.access_token), signed.refresh_token)  # now 401
    await _logout(client, {"Authorization": "Basic dXNlcjpwYXNz"}, "not-a-jwt")

    output = capsys.readouterr().out
    for private in (
        signed.access_token,
        signed.refresh_token,
        f"Bearer {signed.access_token}",
        "dXNlcjpwYXNz",
        str(access.jti),
        access.jti.hex,
        str(refresh.jti),
        str(signed.user_id),
        signed.user_id.hex,
        signed.email,
        signed.email.lower(),
        f"cx:deny:{access.jti}",
    ):
        assert private not in output
    logged = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    requests = [line for line in logged if line["event"] == "http_request"]
    assert [line["path"] for line in requests] == [LOGOUT] * 3  # the capture saw them
