"""Failed sign-ins and enumeration resistance — REQ-SEC-008; ADR 0011 (K2, D8,
C8); Stage 5 decisions S5-D7, S5-D8, S5-D11.

An unknown email and a wrong password get the same answer after the same
Argon2 work; an account's status is read only after its password is right;
``user_id_hash`` appears only once the password has been verified.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr

from app.core.config import Settings
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.db.models.enums import UserStatus
from tests.auth.conftest import (
    ClientFactory,
    CountingHasher,
    password,
    seed_account,
    stored_refresh_tokens,
    stored_users,
)

PATH = "/api/v1/auth/login"
EMAIL = "Reader@Example.ORG"
UNKNOWN = "Nobody.Here@Example.ORG"


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def _access_line(output: str) -> dict[str, Any]:
    (line,) = [line for line in _log_lines(output) if line["event"] == "http_request"]
    return line


def _assert_invalid_credentials(response: Response) -> None:
    assert response.status_code == 401
    error = response.json()["error"]
    assert (error["code"], error["message"]) == (
        "AUTH_INVALID_CREDENTIALS",
        "The email or password is incorrect.",
    )
    assert error["details"] == []
    assert "WWW-Authenticate" not in response.headers  # not a bearer endpoint (C8)


# ------------------------------------------------------- the status matrix

_OUTCOMES = {
    "active-wrong": (UserStatus.ACTIVE, False, 401, "AUTH_INVALID_CREDENTIALS"),
    "disabled-right": (UserStatus.DISABLED, True, 403, "FORBIDDEN_ACCOUNT_DISABLED"),
    "disabled-wrong": (UserStatus.DISABLED, False, 401, "AUTH_INVALID_CREDENTIALS"),
    "pending-right": (
        UserStatus.DELETION_REQUESTED,
        True,
        403,
        "FORBIDDEN_ACCOUNT_DELETION_PENDING",
    ),
    "pending-wrong": (UserStatus.DELETION_REQUESTED, False, 401, "AUTH_INVALID_CREDENTIALS"),
    "null-right": (None, True, 500, "INTERNAL_ERROR"),
    "null-wrong": (None, False, 401, "AUTH_INVALID_CREDENTIALS"),
}


@pytest.mark.parametrize(("status", "right", "http", "code"), _OUTCOMES.values(), ids=_OUTCOMES)
async def test_status_is_read_only_after_a_correct_password(
    client: AsyncClient,
    database: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
    status: UserStatus | None,
    right: bool,
    http: int,
    code: str,
) -> None:
    secret = password(20)
    account_id = await seed_account(
        database, email=EMAIL, password_hash=await PasswordHasher().hash(secret), status=status
    )
    (before,) = await stored_users(database)
    capsys.readouterr()

    response = await client.post(
        PATH, json={"email": EMAIL, "password": secret if right else password(20)}
    )

    assert response.status_code == http
    assert response.json()["error"]["code"] == code
    assert "WWW-Authenticate" not in response.headers
    # No sign-in happened: no token row, no last login, no rehash.
    assert await stored_refresh_tokens(database) == []
    assert await stored_users(database) == [before]
    output = capsys.readouterr().out
    expected_hash = IdentifierHasher(auth_settings).user_id(account_id) if right else None
    assert _access_line(output)["user_id_hash"] == expected_hash
    events = [line["event"] for line in _log_lines(output) if line["module"] == "app.auth"]
    assert events == (["auth_integrity_fault"] if status is None and right else [])


async def test_an_unknown_email_is_401_and_writes_nothing(
    client: AsyncClient, database: SecretStr, capsys: pytest.CaptureFixture[str]
) -> None:
    response = await client.post(PATH, json={"email": UNKNOWN, "password": password()})

    _assert_invalid_credentials(response)
    assert await stored_users(database) == []
    assert await stored_refresh_tokens(database) == []
    assert _access_line(capsys.readouterr().out)["user_id_hash"] is None


# ------------------------------------------------------------- enumeration


async def test_an_unknown_email_and_a_wrong_password_look_the_same(
    app: FastAPI, client_for: ClientFactory, database: SecretStr
) -> None:
    await seed_account(database, email=EMAIL, password_hash=await PasswordHasher().hash(password()))
    # Separate peers, so each is the first attempt in its own rate-limit bucket.
    unknown = await client_for(app, "198.51.100.1").post(
        PATH, json={"email": UNKNOWN, "password": password()}
    )
    wrong = await client_for(app, "198.51.100.2").post(
        PATH, json={"email": EMAIL, "password": password()}
    )

    for response in (unknown, wrong):
        _assert_invalid_credentials(response)
    assert {**unknown.json()["error"], "request_id": ""} == {
        **wrong.json()["error"],
        "request_id": "",
    }
    varying = {"x-request-id", "content-length"}
    assert {k: v for k, v in unknown.headers.items() if k not in varying} == {
        k: v for k, v in wrong.headers.items() if k not in varying
    }
    assert unknown.content.replace(unknown.json()["error"]["request_id"].encode(), b"") == (
        wrong.content.replace(wrong.json()["error"]["request_id"].encode(), b"")
    )


async def test_both_failures_do_one_argon2_verification_and_no_hashing(
    app: FastAPI, client: AsyncClient, hasher: CountingHasher, database: SecretStr
) -> None:
    await seed_account(database, email=EMAIL, password_hash=await PasswordHasher().hash(password()))
    await hasher.verify_dummy(password())  # what start-up does (S5-D11)
    counts = []

    for email in (UNKNOWN, EMAIL, "Another.Unknown@Example.ORG", EMAIL.lower()):
        before = (hasher.verify_calls, hasher.hash_calls)
        response = await client.post(PATH, json={"email": email, "password": password()})
        _assert_invalid_credentials(response)
        counts.append((hasher.verify_calls - before[0], hasher.hash_calls - before[1]))

    assert counts == [(1, 0)] * 4  # one verification each; never a fresh hash


async def test_start_up_makes_the_dummy_hash_once_and_never_again(
    app: FastAPI, client: AsyncClient, hasher: CountingHasher
) -> None:
    async with app.router.lifespan_context(app):
        assert hasher.hash_calls == 1  # made at start-up

        for _ in range(3):
            _assert_invalid_credentials(
                await client.post(PATH, json={"email": UNKNOWN, "password": password()})
            )

        assert hasher.hash_calls == 1  # no hash per unknown email
        assert hasher.verify_calls == 1 + 3  # start-up's own check, then one per request


# --------------------------------------------------------------- the logs


async def test_the_logs_carry_no_email_password_token_or_raw_id(
    client: AsyncClient,
    database: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = password(20)
    account_id = await seed_account(
        database, email=EMAIL, password_hash=await PasswordHasher().hash(secret)
    )
    user_agent = "ConstitutionX/1.0 (unique-agent-" + uuid.uuid4().hex + ")"
    capsys.readouterr()

    success = await client.post(
        PATH, json={"email": f" {EMAIL} ", "password": secret}, headers={"User-Agent": user_agent}
    )
    await client.post(PATH, json={"email": EMAIL, "password": password()})
    await client.post(PATH, json={"email": UNKNOWN, "password": password()})

    output = capsys.readouterr().out
    data = success.json()["data"]
    (user,) = await stored_users(database)
    for private in (
        EMAIL,
        EMAIL.lower(),
        UNKNOWN,
        "Reader",
        secret,
        user["password_hash"],
        data["access_token"],
        data["refresh_token"],
        str(account_id),
        account_id.hex,
        user_agent,
        auth_settings.jwt_secret.get_secret_value(),
    ):
        assert private not in output
    access = [line for line in _log_lines(output) if line["event"] == "http_request"]
    assert [line["user_id_hash"] for line in access] == [
        IdentifierHasher(auth_settings).user_id(account_id),
        None,
        None,
    ]


# ------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "body",
    [
        {"email": "reader.example.org", "password": "x"},
        {"email": "Reader @Example.ORG", "password": "x"},
        {"email": EMAIL, "password": ""},
        {"email": EMAIL},
        {"email": EMAIL, "password": "x", "user_id": str(uuid.uuid4())},
    ],
    ids=["malformed-email", "inner-whitespace", "empty-password", "missing-password", "user-id"],
)
async def test_an_invalid_body_is_400_before_the_limiter(
    client: AsyncClient, body: dict[str, Any]
) -> None:
    response = await client.post(PATH, json=body)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "X-RateLimit-Limit" not in response.headers
