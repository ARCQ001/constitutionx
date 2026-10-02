"""``POST /api/v1/auth/login`` — a successful sign-in: the token pair, the
refresh-token row, ``last_login_at`` and rehashing. ADR 0011 (K1, C9, REQ-SEC-007);
Stage 5 decisions S5-D6, S5-D10 and correction C1.

Failed sign-ins and enumeration are in ``test_login_outcomes.py``; limits,
races and failures in ``test_login_limits.py``.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import jwt
import pytest
from argon2 import PasswordHasher as Argon2Hasher
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.tokens import CLAIMS, TokenService, TokenType
from app.schemas.auth import BEARER
from tests.auth.conftest import (
    ClientFactory,
    password,
    seed_account,
    stored_refresh_tokens,
    stored_users,
)

PATH = "/api/v1/auth/login"
EMAIL = "Reader@Example.ORG"
USER_AGENT = "ConstitutionX/1.0 (Android 14; test)"
CURRENT_PROFILE = "$argon2id$v=19$m=19456,t=2,p=1$"


@pytest.fixture
async def account(database: SecretStr) -> tuple[uuid.UUID, str]:
    secret = password(20)
    account_id = await seed_account(
        database, email=EMAIL, password_hash=await PasswordHasher().hash(secret)
    )
    return account_id, secret


def _claims(token: str) -> dict[str, Any]:
    """The payload as issued, read without verification to inspect every claim."""
    payload: dict[str, Any] = jwt.decode(token, options={"verify_signature": False})
    return payload


# ------------------------------------------------------------------ success


async def test_a_sign_in_is_200_with_exactly_the_token_pair(
    client: AsyncClient, account: tuple[uuid.UUID, str]
) -> None:
    _, secret = account

    response = await client.post(PATH, json={"email": EMAIL, "password": secret})

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"data", "meta"}
    assert payload["meta"] == {}
    assert set(payload["data"]) == {
        "token_type",
        "access_token",
        "expires_in",
        "refresh_token",
        "refresh_expires_in",
    }
    assert payload["data"]["token_type"] == BEARER
    assert (response.headers["X-RateLimit-Limit"], response.headers["X-RateLimit-Remaining"]) == (
        "5",
        "4",
    )
    assert response.headers["X-RateLimit-Reset"] == "60"
    assert response.headers["Cache-Control"] == "no-store"
    assert "WWW-Authenticate" not in response.headers


@pytest.mark.parametrize(
    "submitted",
    [
        "  Reader@Example.ORG  ",
        "reader@example.org",
        "READER@EXAMPLE.ORG",
        "\treader@Example.org\n",
    ],
    ids=["padded", "lower-case", "upper-case", "padded-mixed-case"],
)
async def test_any_casing_or_padding_signs_in_to_the_same_account(
    client: AsyncClient, account: tuple[uuid.UUID, str], auth_settings: Settings, submitted: str
) -> None:
    account_id, secret = account

    response = await client.post(PATH, json={"email": submitted, "password": secret})

    assert response.status_code == 200
    access = response.json()["data"]["access_token"]
    assert TokenService(auth_settings).verify(access, TokenType.ACCESS).sub == account_id


# ------------------------------------------------------------------- tokens


async def test_both_tokens_carry_exactly_the_approved_claims(
    client: AsyncClient, account: tuple[uuid.UUID, str], auth_settings: Settings
) -> None:
    account_id, secret = account
    tokens = TokenService(auth_settings)

    data = (await client.post(PATH, json={"email": EMAIL, "password": secret})).json()["data"]

    access = tokens.verify(data["access_token"], TokenType.ACCESS)
    refresh = tokens.verify(data["refresh_token"], TokenType.REFRESH)
    assert access.sub == refresh.sub == account_id
    assert access.jti != refresh.jti
    assert data["expires_in"] == access.exp - access.iat == auth_settings.jwt_access_ttl_seconds
    assert data["refresh_expires_in"] == refresh.exp - refresh.iat
    assert data["refresh_expires_in"] == auth_settings.jwt_refresh_ttl_seconds
    for token in (data["access_token"], data["refresh_token"]):
        claims = _claims(token)
        assert set(claims) == CLAIMS  # sub, jti, iat, exp, type — nothing else
        assert jwt.get_unverified_header(token)["alg"] == "HS256"
        rendered = json.dumps(claims)
        for private in (EMAIL, EMAIL.lower(), "Reader", secret):
            assert private not in rendered
        secrets = (auth_settings.jwt_secret, auth_settings.identifier_hash_secret)
        assert all(value.get_secret_value() not in rendered for value in secrets)


async def test_the_refresh_row_matches_the_refresh_token(
    client: AsyncClient,
    account: tuple[uuid.UUID, str],
    auth_settings: Settings,
    database: SecretStr,
) -> None:
    account_id, secret = account

    response = await client.post(
        PATH, json={"email": EMAIL, "password": secret}, headers={"User-Agent": USER_AGENT}
    )

    refresh = TokenService(auth_settings).verify(
        response.json()["data"]["refresh_token"], TokenType.REFRESH
    )
    (row,) = await stored_refresh_tokens(database)
    assert (row["user_id"], row["jti"]) == (account_id, refresh.jti)
    assert row["issued_at"] == datetime.fromtimestamp(refresh.iat, UTC)
    assert row["expires_at"] == datetime.fromtimestamp(refresh.exp, UTC)
    assert row["user_agent_hash"] == IdentifierHasher(auth_settings).user_agent(USER_AGENT)
    assert USER_AGENT not in str(row.values())  # only its keyed hash is stored
    assert (row["revoked_at"], row["replaced_by"]) == (None, None)  # no rotation (Stage 6)


async def test_without_a_user_agent_the_hash_is_null(
    app: FastAPI, client_for: ClientFactory, account: tuple[uuid.UUID, str], database: SecretStr
) -> None:
    _, secret = account
    client = client_for(app)
    client.headers.pop("User-Agent", None)

    response = await client.post(PATH, json={"email": EMAIL, "password": secret})

    assert response.status_code == 200
    (row,) = await stored_refresh_tokens(database)
    assert row["user_agent_hash"] is None


async def test_last_login_is_the_sign_in_time_and_each_sign_in_gets_its_own_row(
    client: AsyncClient,
    account: tuple[uuid.UUID, str],
    auth_settings: Settings,
    database: SecretStr,
) -> None:
    _, secret = account

    first = await client.post(PATH, json={"email": EMAIL, "password": secret})
    second = await client.post(PATH, json={"email": EMAIL, "password": secret})

    tokens = TokenService(auth_settings)
    latest = tokens.verify(second.json()["data"]["refresh_token"], TokenType.REFRESH)
    earlier = tokens.verify(first.json()["data"]["refresh_token"], TokenType.REFRESH)
    (user,) = await stored_users(database)
    assert user["last_login_at"] == datetime.fromtimestamp(latest.iat, UTC)
    rows = await stored_refresh_tokens(database)
    assert {row["jti"] for row in rows} == {earlier.jti, latest.jti}


# ------------------------------------------------------------------- rehash


async def test_a_hash_with_older_parameters_is_replaced_on_sign_in(
    client: AsyncClient, database: SecretStr
) -> None:
    secret = password(20)
    older = Argon2Hasher(time_cost=1, memory_cost=19_456, parallelism=1).hash(secret)
    await seed_account(database, email=EMAIL, password_hash=older)

    response = await client.post(PATH, json={"email": EMAIL, "password": secret})

    assert response.status_code == 200
    (user,) = await stored_users(database)
    assert user["password_hash"] != older
    assert user["password_hash"].startswith(CURRENT_PROFILE)
    assert await PasswordHasher().verify(user["password_hash"], secret)
    assert user["last_login_at"] is not None
    assert len(await stored_refresh_tokens(database)) == 1


async def test_a_current_hash_is_kept(
    client: AsyncClient, account: tuple[uuid.UUID, str], database: SecretStr
) -> None:
    _, secret = account
    (before,) = await stored_users(database)

    await client.post(PATH, json={"email": EMAIL, "password": secret})

    (after,) = await stored_users(database)
    assert after["password_hash"] == before["password_hash"]
