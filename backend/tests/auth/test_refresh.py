"""``POST /api/v1/auth/refresh`` — rotation, absolute lifetime and JWT refusals.
ADR 0011 (K1, K2, D4, C8, "Refresh rotation and reuse"); Stage 6 decisions
S6-D4 to S6-D6, S6-D9.

Reuse, revoked rows and account status are in ``test_refresh_reuse.py``;
limits, failures and logs in ``test_refresh_limits.py``. Tokens that must be
malformed or forged are built here with the test run's own synthetic secret.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import jwt
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import update

from app.core.config import Settings
from app.core.identifiers import IdentifierHasher
from app.core.tokens import TokenService, TokenType
from app.db.models.identity import RefreshToken
from app.schemas.auth import BEARER
from tests.auth.conftest import (
    LOGIN_USER_AGENT,
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    SignedIn,
    execute,
    sign_in,
    stored_refresh_tokens,
)
from tests.database.conftest import settings_for

PATH = "/api/v1/auth/refresh"
REFRESH_USER_AGENT = "ConstitutionX/1.0 (refresh)"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _refresh(
    client: AsyncClient, token: str, user_agent: str | None = REFRESH_USER_AGENT
) -> Response:
    headers = {"User-Agent": user_agent} if user_agent is not None else {}
    return await client.post(PATH, json={"refresh_token": token}, headers=headers)


def _utc(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _by_jti(rows: list[dict[str, Any]]) -> dict[uuid.UUID, dict[str, Any]]:
    return {row["jti"]: row for row in rows}


# ------------------------------------------------------------------ rotation


async def test_a_refresh_is_200_with_a_rotated_token_pair(
    client: AsyncClient, signed: SignedIn, auth_settings: Settings
) -> None:
    response = await _refresh(client, signed.refresh_token)

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"data", "meta"}
    data = payload["data"]
    assert set(data) == {
        "token_type",
        "access_token",
        "expires_in",
        "refresh_token",
        "refresh_expires_in",
    }
    assert data["token_type"] == BEARER
    tokens = TokenService(auth_settings)
    access = tokens.verify(data["access_token"], TokenType.ACCESS)
    refresh = tokens.verify(data["refresh_token"], TokenType.REFRESH)
    used = tokens.verify(signed.refresh_token, TokenType.REFRESH)
    assert access.sub == refresh.sub == signed.user_id
    assert refresh.jti != used.jti
    assert data["expires_in"] == access.exp - access.iat == auth_settings.jwt_access_ttl_seconds
    assert data["refresh_expires_in"] == refresh.exp - refresh.iat
    assert refresh.exp == used.exp  # the family's expiry, never extended (D4)
    assert (response.headers["X-RateLimit-Limit"], response.headers["X-RateLimit-Remaining"]) == (
        "30",
        "29",
    )
    assert response.headers["Cache-Control"] == "no-store"
    assert "WWW-Authenticate" not in response.headers


async def test_the_rotation_is_recorded_on_both_rows(
    client: AsyncClient, signed: SignedIn, auth_settings: Settings, database: SecretStr
) -> None:
    tokens = TokenService(auth_settings)
    used = tokens.verify(signed.refresh_token, TokenType.REFRESH)

    data = (await _refresh(client, signed.refresh_token)).json()["data"]

    successor = tokens.verify(data["refresh_token"], TokenType.REFRESH)
    rows = _by_jti(await stored_refresh_tokens(database))
    assert set(rows) == {used.jti, successor.jti}
    old, new = rows[used.jti], rows[successor.jti]
    assert (old["revoked_at"], old["replaced_by"]) == (_utc(successor.iat), successor.jti)
    assert (new["user_id"], new["issued_at"]) == (signed.user_id, _utc(successor.iat))
    assert new["expires_at"] == old["expires_at"] == _utc(used.exp)
    assert (new["revoked_at"], new["replaced_by"]) == (None, None)
    identifiers = IdentifierHasher(auth_settings)
    assert new["user_agent_hash"] == identifiers.user_agent(REFRESH_USER_AGENT)  # S6-D5
    assert old["user_agent_hash"] == identifiers.user_agent(LOGIN_USER_AGENT)
    assert REFRESH_USER_AGENT not in str(new.values())


async def test_without_a_user_agent_the_successor_hash_is_null(
    app: FastAPI, client_for: ClientFactory, signed: SignedIn, database: SecretStr
) -> None:
    client = client_for(app)
    client.headers.pop("User-Agent", None)

    response = await _refresh(client, signed.refresh_token, user_agent=None)

    assert response.status_code == 200
    rows = await stored_refresh_tokens(database)
    assert sorted(row["user_agent_hash"] is None for row in rows) == [False, True]


async def test_a_chain_keeps_the_familys_expiry(
    client: AsyncClient, signed: SignedIn, auth_settings: Settings, database: SecretStr
) -> None:
    tokens = TokenService(auth_settings)
    first = tokens.verify(signed.refresh_token, TokenType.REFRESH)
    second_token = (await _refresh(client, signed.refresh_token)).json()["data"]["refresh_token"]
    third_token = (await _refresh(client, second_token)).json()["data"]["refresh_token"]
    second = tokens.verify(second_token, TokenType.REFRESH)
    third = tokens.verify(third_token, TokenType.REFRESH)

    rows = _by_jti(await stored_refresh_tokens(database))

    assert first.exp == second.exp == third.exp
    assert {row["expires_at"] for row in rows.values()} == {_utc(first.exp)}
    assert rows[first.jti]["replaced_by"] == second.jti
    assert rows[second.jti]["replaced_by"] == third.jti
    assert (rows[third.jti]["revoked_at"], rows[third.jti]["replaced_by"]) == (None, None)


# ------------------------------------------------------- absolute lifetime (D4)


@pytest.mark.parametrize(
    "remaining", [1, 3_600, 29 * 86_400], ids=["1-second", "1-hour", "29-days"]
)
async def test_refresh_expires_in_is_what_remains_of_the_family(
    app: FastAPI,
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    remaining: int,
) -> None:
    family_exp = TokenService(auth_settings).verify(signed.refresh_token, TokenType.REFRESH).exp
    app.state.token_service = TokenService(auth_settings, clock=lambda: family_exp - remaining)

    response = await _refresh(client, signed.refresh_token)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["refresh_expires_in"] == remaining
    successor = jwt.decode(data["refresh_token"], options={"verify_signature": False})
    assert successor["exp"] == family_exp  # never later than the family's
    assert {row["expires_at"] for row in await stored_refresh_tokens(database)} == {
        _utc(family_exp)
    }


async def test_at_the_familys_expiry_the_session_has_ended(
    app: FastAPI,
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
) -> None:
    """S6-D4: the expiry arrives between verifying the token and issuing its successor."""
    family_exp = TokenService(auth_settings).verify(signed.refresh_token, TokenType.REFRESH).exp
    app.state.token_service = TokenService(auth_settings, clock=lambda: family_exp)
    before = await stored_refresh_tokens(database)

    response = await _refresh(client, signed.refresh_token)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    assert await stored_refresh_tokens(database) == before  # no successor; nothing revoked


async def test_a_stored_expiry_already_past_ends_the_session(
    client: AsyncClient, signed: SignedIn, database: SecretStr
) -> None:
    await execute(
        database,
        update(RefreshToken).values(expires_at=datetime.fromtimestamp(time.time() - 60, UTC)),
    )
    before = await stored_refresh_tokens(database)

    response = await _refresh(client, signed.refresh_token)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    assert await stored_refresh_tokens(database) == before


# ------------------------------------------------------------- JWT refusals


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _claims(**changes: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 3_600,
        "type": "refresh",
    }
    claims.update(changes)
    return claims


def _signed(settings: Settings, claims: dict[str, Any], *, key: str | None = None) -> str:
    secret = key if key is not None else settings.jwt_secret.get_secret_value()
    return jwt.encode(claims, secret, algorithm="HS256")


_TokenFactory = Callable[[Settings, SignedIn], str]
_REFUSALS: dict[str, tuple[_TokenFactory, str]] = {
    "malformed": (lambda _s, _i: "not-a-jwt", "AUTH_TOKEN_INVALID"),
    "three-bad-parts": (lambda _s, _i: "aaa.bbb.ccc", "AUTH_TOKEN_INVALID"),
    "bad-signature": (
        lambda s, _i: _signed(s, _claims(), key=secrets.token_urlsafe(48)),
        "AUTH_TOKEN_INVALID",
    ),
    "alg-none": (
        lambda _s, _i: (
            _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
            + "."
            + _b64(json.dumps(_claims()).encode())
            + "."
        ),
        "AUTH_TOKEN_INVALID",
    ),
    "access-token": (lambda _s, i: i.access_token, "AUTH_TOKEN_INVALID"),
    "future-iat": (
        lambda s, _i: (
            TokenService(s, clock=lambda: int(time.time()) + 3_600)
            .issue(uuid.uuid4(), TokenType.REFRESH)
            .token
        ),
        "AUTH_TOKEN_INVALID",
    ),
    "extra-claim": (lambda s, _i: _signed(s, _claims(email="a@b.co")), "AUTH_TOKEN_INVALID"),
    "missing-claim": (
        lambda s, _i: _signed(s, {k: v for k, v in _claims().items() if k != "jti"}),
        "AUTH_TOKEN_INVALID",
    ),
    "non-uuid-sub": (lambda s, _i: _signed(s, _claims(sub="user-1")), "AUTH_TOKEN_INVALID"),
    "expired": (
        lambda s, _i: (
            TokenService(s, clock=lambda: int(time.time()) - s.jwt_refresh_ttl_seconds - 60)
            .issue(uuid.uuid4(), TokenType.REFRESH)
            .token
        ),
        "AUTH_SESSION_EXPIRED",
    ),
}


@pytest.mark.parametrize(("make", "code"), _REFUSALS.values(), ids=_REFUSALS)
async def test_a_token_that_does_not_verify_touches_neither_redis_nor_postgresql(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    auth_settings: Settings,
    make: _TokenFactory,
    code: str,
) -> None:
    """Both upstreams are out of reach here: any use of them would be a 503."""
    unreachable = app_for(settings_for(REFUSED_DSN, REFUSED_REDIS_URL))
    token = make(auth_settings, signed)

    response = await _refresh(client_for(unreachable), token)

    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == code
    assert "X-RateLimit-Limit" not in response.headers  # the limiter never ran
    assert "WWW-Authenticate" not in response.headers  # not a bearer endpoint (C8)
    assert token not in response.text


async def test_an_over_long_token_is_a_400(client: AsyncClient) -> None:
    response = await _refresh(client, "x" * 2_049)

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [
        {"field": "refresh_token", "issue": "must be at most 2048 characters"}
    ]
