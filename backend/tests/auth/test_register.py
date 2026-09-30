"""``POST /api/v1/auth/register`` — ADR 0011 (K1, K2, C1–C6, C9); Stage 5 plan
(S5-D2, S5-D8, S5-D9, C1).

The real application on the suite's own PostgreSQL and Redis. Duplicates and
races are in ``test_register_races.py``; rate limits and upstream failures in
``test_register_limits.py``.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.passwords import PasswordHasher
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    ClientFactory,
    CountingHasher,
    password,
    stored_refresh_tokens,
    stored_users,
)

PATH = "/api/v1/auth/register"
PROFILE_KEYS = {"id", "email", "display_name", "timezone_offset_minutes", "created_at"}


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


# ------------------------------------------------------------------- success


async def test_a_registration_is_201_with_exactly_the_profile(client: AsyncClient) -> None:
    body = {"email": "   Reader@Example.ORG   ", "password": password(), "display_name": "  Asha  "}

    response = await client.post(PATH, json=body)

    assert response.status_code == 201
    payload = response.json()
    assert set(payload) == {"data", "meta"}
    assert payload["meta"] == {}
    profile = payload["data"]
    assert set(profile) == PROFILE_KEYS
    assert profile["email"] == "Reader@Example.ORG"  # trimmed, casing kept (C1)
    assert profile["display_name"] == "Asha"
    assert profile["timezone_offset_minutes"] == 0
    assert uuid.UUID(profile["id"]).version == 4
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", profile["created_at"])  # C9
    assert response.headers["X-RateLimit-Limit"] == "3"  # C6: the limiter ran
    assert response.headers["X-RateLimit-Remaining"] == "2"
    assert response.headers["X-RateLimit-Reset"] == "3600"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]
    assert "Retry-After" not in response.headers


async def test_the_account_is_stored_exactly_as_approved(
    client: AsyncClient, database: SecretStr
) -> None:
    secret = password(20)

    response = await client.post(PATH, json={"email": " Reader@Example.ORG ", "password": secret})

    (row,) = await stored_users(database)
    assert str(row["id"]) == response.json()["data"]["id"]
    assert row["email"] == "Reader@Example.ORG"
    assert row["status"].value == "active"
    assert row["timezone_offset_minutes"] == 0
    assert row["display_name"] is None
    assert row["last_login_at"] is None
    assert row["password_hash"].startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert await PasswordHasher().verify(row["password_hash"], secret)
    assert all(secret not in str(value) for value in row.values())
    assert await stored_refresh_tokens(database) == []  # registration issues no token


async def test_the_response_carries_no_password_hash_or_token(
    client: AsyncClient, database: SecretStr
) -> None:
    secret = password(24)

    response = await client.post(PATH, json={"email": "a@example.org", "password": secret})

    stored_hash = (await stored_users(database))[0]["password_hash"]
    for leaked in (secret, stored_hash, "password", "token", "eyJ", "status"):
        assert leaked not in response.text


# ------------------------------------------------------------ validation


_INVALID = {
    "malformed-email": {"email": "reader.example.org", "password": password()},
    "inner-whitespace": {"email": "Reader @Example.ORG", "password": password()},
    "short-password": {"email": "a@example.org", "password": password(11)},
    "long-password": {"email": "a@example.org", "password": password(129)},
    "missing-password": {"email": "a@example.org"},
    "unknown-field": {"email": "a@example.org", "password": password(), "status": "active"},
}


@pytest.mark.parametrize("body", _INVALID.values(), ids=_INVALID)
async def test_an_invalid_body_is_400_and_creates_nothing(
    client: AsyncClient, database: SecretStr, body: dict[str, Any]
) -> None:
    response = await client.post(PATH, json=body)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "X-RateLimit-Limit" not in response.headers  # rejected before the limiter
    assert await stored_users(database) == []
    for value in body.values():
        assert value not in response.text  # nothing submitted is repeated


async def test_a_validation_error_never_repeats_the_password(client: AsyncClient) -> None:
    secret = password(11)

    response = await client.post(PATH, json={"email": "a@example.org", "password": secret})

    assert response.json()["error"]["details"] == [
        {"field": "password", "issue": "must be at least 12 characters"}
    ]
    assert secret not in response.text


# -------------------------------------------------------------- logging


async def test_the_logs_carry_no_email_password_hash_or_user_id(
    app: FastAPI,
    client_for: ClientFactory,
    client: AsyncClient,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = password(18)
    await client.post(PATH, json={"email": " Reader@Example.ORG ", "password": secret})
    await client_for(app, "198.51.100.1").post(  # a duplicate, from another peer
        PATH, json={"email": "reader@example.org", "password": secret}
    )
    await client.post(PATH, json={"email": "Reader@Example.ORG", "password": "short"})

    output = capsys.readouterr().out
    row = (await stored_users(database))[0]
    for raw in (
        "Reader@Example.ORG",
        "reader@example.org",
        "Reader",
        secret,
        row["password_hash"],
        str(row["id"]),
        row["id"].hex,
    ):
        assert raw not in output
    lines = _log_lines(output)
    assert {line["event"] for line in lines if line["module"].startswith("app")} == {"http_request"}
    assert all(line["user_id_hash"] is None for line in lines)  # S5-D8: none at registration


# ------------------------------------------------------- unexpected failure


async def test_an_unexpected_failure_is_the_internal_error_envelope(
    client: AsyncClient,
    database: SecretStr,
    hasher: CountingHasher,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = password(16)

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("insert failed near " + secret)

    monkeypatch.setattr(AuthRepository, "insert_user_unless_email_taken", broken)

    response = await client.post(PATH, json={"email": "a@example.org", "password": secret})

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert "insert failed" not in response.text
    assert secret not in response.text
    assert secret not in capsys.readouterr().out  # the message is never logged
    assert await stored_users(database) == []
    assert hasher.hash_calls == 1
