"""``DELETE /api/v1/auth/me`` — the receipt, what it changes and the password.
ADR 0011 (K1, K2, B2, C1, C3, C5, C6, C8, C9, D5 to D7); §47.1; Stage 8
decisions S8-D5 to S8-D9, S8-D14.

Limits are in ``test_me_delete_limits.py``, failures and logs in
``test_me_delete_failures.py``, races in ``test_me_delete_races.py``. Deletion
requests come from their own peer address, so the sign-in that set an account
up does not show in their rate-limit counts. Passwords are synthetic.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from argon2 import PasswordHasher as Argon2Hasher
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from redis import Redis as SyncRedis
from sqlalchemy import select, update

from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.request_context import REQUEST_ID_HEADER
from app.core.tokens import TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.services.auth_service import PURGE_DELAY
from tests.auth.conftest import (
    ClientFactory,
    CountingHasher,
    bearer,
    execute,
    password,
    seed_account,
)

ME = "/api/v1/auth/me"
DELETING_PEER = "198.51.100.23"
RECEIPT_FIELDS = {"status", "deletion_requested_at", "purge_after"}


@dataclass(frozen=True)
class Member:
    """An active account, signed in through the real login endpoint."""

    user_id: uuid.UUID
    email: str
    secret: str = field(repr=False)  # credentials: never in a repr
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


async def _login(client: AsyncClient, email: str, secret: str) -> dict[str, Any]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": secret})
    assert response.status_code == 200
    data: dict[str, Any] = response.json()["data"]
    return data


async def _member(
    client: AsyncClient, database: SecretStr, email: str, secret: str | None = None
) -> Member:
    secret = secret or password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    tokens = await _login(client, email, secret)
    return Member(user_id, email, secret, tokens["access_token"], tokens["refresh_token"])


@pytest.fixture
async def member(client: AsyncClient, database: SecretStr) -> Member:
    return await _member(client, database, "Reader@Example.ORG")


@pytest.fixture
def deleter(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(app, DELETING_PEER)


async def _delete(client: AsyncClient, token: str, secret: Any, **params: str) -> Response:
    body = {"password": secret}
    return await client.request("DELETE", ME, json=body, params=params, headers=bearer(token))


async def _row(database: SecretStr, user_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await execute(database, select(User.__table__).where(User.id == user_id))
    return row


async def _tokens(database: SecretStr, user_id: uuid.UUID) -> dict[uuid.UUID, dict[str, Any]]:
    rows = await execute(
        database, select(RefreshToken.__table__).where(RefreshToken.user_id == user_id)
    )
    return {row["jti"]: row for row in rows}


def _jti(settings: Settings, access_token: str) -> uuid.UUID:
    return TokenService(settings).verify(access_token, TokenType.ACCESS).jti


def _denied_ttl_ms(owned_redis: SecretStr, jti: uuid.UUID) -> int:
    """The denylist entry's remaining time in ms; -2 if there is none."""
    with SyncRedis.from_url(owned_redis.get_secret_value(), socket_timeout=2) as redis:
        return int(redis.pttl(f"cx:deny:{jti}"))


def _instant(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _limit_headers(response: Response) -> tuple[str | None, ...]:
    names = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
    return tuple(response.headers.get(name) for name in names)


# --------------------------------------------------------------- success


async def test_a_request_is_a_202_receipt_of_the_stored_times(
    deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    started = datetime.now(UTC)
    response = await _delete(deleter, member.access_token, member.secret)
    finished = datetime.now(UTC)

    assert response.status_code == 202
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers[REQUEST_ID_HEADER]
    assert "WWW-Authenticate" not in response.headers
    assert _limit_headers(response) == ("5", "4", "60")  # the sign-in limit counted it (S8-D6)
    body = response.json()
    assert (set(body), body["meta"], set(body["data"])) == ({"data", "meta"}, {}, RECEIPT_FIELDS)
    data = body["data"]
    assert data["status"] == "deletion_requested"
    requested, purge = _instant(data["deletion_requested_at"]), _instant(data["purge_after"])
    assert purge - requested == timedelta(days=30)
    row = await _row(database, member.user_id)
    assert started <= row["deletion_requested_at"] <= finished  # the application clock
    assert row["purge_after"] - row["deletion_requested_at"] == PURGE_DELAY  # to the microsecond
    assert row["deletion_requested_at"].replace(microsecond=0) == requested  # C9: to the second
    assert row["purge_after"].replace(microsecond=0) == purge


async def test_the_account_is_marked_and_nothing_else_about_it_changes(
    deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    await execute(
        database,
        update(User).where(User.id == member.user_id).values(display_name="Reader One"),
    )
    before = await _row(database, member.user_id)

    assert (await _delete(deleter, member.access_token, member.secret)).status_code == 202

    after = await _row(database, member.user_id)
    assert after["status"] is UserStatus.DELETION_REQUESTED
    changed = {name for name in after if after[name] != before[name]}
    assert changed == {"status", "deletion_requested_at", "purge_after", "updated_at"}
    assert after["updated_at"] > before["updated_at"]


async def test_every_live_refresh_token_is_revoked_at_that_instant(
    client: AsyncClient, deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    other = await _member(client, database, "someone.else@example.org")
    second = await _login(client, member.email, member.secret)
    rotated = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": member.refresh_token}
    )
    assert rotated.status_code == 200  # the first session's token now has a successor
    before, others_before = (
        await _tokens(database, member.user_id),
        await _tokens(database, other.user_id),
    )
    assert len(before) == 3  # the rotated token, its successor, the second session

    assert (await _delete(deleter, second["access_token"], member.secret)).status_code == 202

    instant = (await _row(database, member.user_id))["deletion_requested_at"]
    after = await _tokens(database, member.user_id)
    for jti, row in before.items():
        if row["revoked_at"] is None:  # live: revoked now, nothing else touched
            assert after[jti]["revoked_at"] == instant
            assert {**after[jti], "revoked_at": None, "updated_at": row["updated_at"]} == row
        else:  # already revoked by its rotation: kept as it was
            assert after[jti] == row
            assert row["replaced_by"] is not None
    assert await _tokens(database, other.user_id) == others_before


async def test_only_the_access_token_in_use_is_denylisted(
    client: AsyncClient,
    deleter: AsyncClient,
    member: Member,
    database: SecretStr,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    second = await _login(client, member.email, member.secret)
    used = TokenService(auth_settings).verify(second["access_token"], TokenType.ACCESS)

    assert (await _delete(deleter, second["access_token"], member.secret)).status_code == 202

    remaining_ms = used.exp * 1000 - time.time_ns() // 1_000_000
    assert 0 < _denied_ttl_ms(owned_redis, used.jti) <= remaining_ms + 50  # never beyond it
    assert _denied_ttl_ms(owned_redis, _jti(auth_settings, member.access_token)) == -2


async def test_afterwards_no_session_of_the_account_works(
    client: AsyncClient, deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    """§47.1: all sessions revoked immediately; the account cannot be used."""
    second = await _login(client, member.email, member.secret)

    assert (await _delete(deleter, member.access_token, member.secret)).status_code == 202

    in_use, other_session = bearer(member.access_token), bearer(second["access_token"])
    attempts = [
        await client.get(ME, headers=in_use),  # denylisted
        await client.patch(ME, json={"display_name": "x"}, headers=in_use),
        await _delete(deleter, member.access_token, member.secret),
        await client.get(ME, headers=other_session),  # D5: no longer active
        await client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": second["refresh_token"]},
            headers=other_session,
        ),
    ]
    for response in attempts:
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
        assert response.headers["WWW-Authenticate"] == "Bearer"
    for refresh_token in (member.refresh_token, second["refresh_token"]):
        refused = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
        assert refused.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    right = await client.post(
        "/api/v1/auth/login", json={"email": member.email, "password": member.secret}
    )
    wrong = await client.post(
        "/api/v1/auth/login", json={"email": member.email, "password": password()}
    )
    assert (right.status_code, right.json()["error"]["code"]) == (
        403,
        "FORBIDDEN_ACCOUNT_DELETION_PENDING",
    )
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (401, "AUTH_INVALID_CREDENTIALS")


async def test_a_token_at_the_end_of_its_life_needs_no_entry_and_still_fails(
    app: FastAPI,
    client: AsyncClient,
    deleter: AsyncClient,
    member: Member,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    """S4-D1: nothing is written for a token past its life; D5 refuses it anyway."""
    used = TokenService(auth_settings).verify(member.access_token, TokenType.ACCESS)
    app.state.denylist = AccessTokenDenylist(app.state.redis, clock=lambda: used.exp * 1000)

    assert (await _delete(deleter, member.access_token, member.secret)).status_code == 202

    assert _denied_ttl_ms(owned_redis, used.jti) == -2
    refused = await client.get(ME, headers=bearer(member.access_token))
    assert refused.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"


async def test_with_no_live_refresh_token_the_request_still_succeeds(
    deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    await execute(database, update(RefreshToken).values(revoked_at=RefreshToken.issued_at))
    before = await _tokens(database, member.user_id)

    assert (await _delete(deleter, member.access_token, member.secret)).status_code == 202
    assert await _tokens(database, member.user_id) == before


async def test_one_verification_and_no_rehash_even_for_older_parameters(
    client: AsyncClient, deleter: AsyncClient, hasher: CountingHasher, database: SecretStr
) -> None:
    """S8-D9: the account is leaving; its hash is not upgraded."""
    secret = password(20)
    older = Argon2Hasher(time_cost=1, memory_cost=19_456, parallelism=1).hash(secret)
    user_id = await seed_account(database, email="older@example.org", password_hash=older)
    tokens = await _login(client, "older@example.org", secret)  # login itself rehashes …
    await execute(database, update(User).values(password_hash=older))  # … so restore the old one
    verifications, hashes = hasher.verify_calls, hasher.hash_calls

    assert (await _delete(deleter, tokens["access_token"], secret)).status_code == 202

    assert (hasher.verify_calls, hasher.hash_calls) == (verifications + 1, hashes)
    assert (await _row(database, user_id))["password_hash"] == older


async def test_identity_comes_from_the_token_alone(
    client: AsyncClient, deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    other = await _member(client, database, "someone.else@example.org")
    other_before = await _row(database, other.user_id)

    response = await _delete(
        deleter, member.access_token, member.secret, user_id=str(other.user_id)
    )

    assert response.status_code == 202
    assert (await _row(database, member.user_id))["status"] is UserStatus.DELETION_REQUESTED
    assert await _row(database, other.user_id) == other_before
    assert (await client.get(ME, headers=bearer(other.access_token))).status_code == 200


async def test_the_access_log_records_the_request_without_secrets(
    deleter: AsyncClient,
    member: Member,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    capsys.readouterr()
    wrong = password(18)

    await _delete(deleter, member.access_token, wrong)
    await _delete(deleter, member.access_token, member.secret)

    output = capsys.readouterr().out
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    access = [line for line in lines if line["event"] == "http_request"]
    expected = IdentifierHasher(auth_settings).user_id(member.user_id)
    assert [(line["method"], line["path"]) for line in access] == [("DELETE", ME)] * 2
    assert [(line["status_code"], line["error_code"]) for line in access] == [
        (401, "AUTH_INVALID_CREDENTIALS"),
        (202, None),
    ]
    assert [line["user_id_hash"] for line in access] == [expected, expected]
    for private in (wrong, member.secret, member.access_token, member.email, str(member.user_id)):
        assert private not in output


# -------------------------------------------------------------- password


async def test_a_wrong_password_is_a_401_and_changes_nothing(
    client: AsyncClient,
    deleter: AsyncClient,
    member: Member,
    database: SecretStr,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    before = (await _row(database, member.user_id), await _tokens(database, member.user_id))

    response = await _delete(deleter, member.access_token, password(18))

    assert response.status_code == 401
    assert response.json()["error"] == {
        "code": "AUTH_INVALID_CREDENTIALS",
        "message": "The email or password is incorrect.",
        "request_id": response.headers[REQUEST_ID_HEADER],
        "details": [],
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"  # S8-D5
    assert _limit_headers(response) == ("5", "4", "60")
    assert (await _row(database, member.user_id), await _tokens(database, member.user_id)) == before
    assert _denied_ttl_ms(owned_redis, _jti(auth_settings, member.access_token)) == -2
    assert (await client.get(ME, headers=bearer(member.access_token))).status_code == 200


async def test_the_password_is_compared_exactly_as_sent(
    client: AsyncClient, deleter: AsyncClient, database: SecretStr
) -> None:
    padded = "  " + password(16) + "  "
    account = await _member(client, database, "padded@example.org", padded)

    trimmed = await _delete(deleter, account.access_token, padded.strip())
    exact = await _delete(deleter, account.access_token, padded)

    assert (trimmed.status_code, exact.status_code) == (401, 202)


_REJECTED: dict[str, tuple[Any, list[dict[str, str]]]] = {
    "missing": ({}, [{"field": "password", "issue": "is required"}]),
    "empty": ({"password": ""}, [{"field": "password", "issue": "must be at least 1 characters"}]),
    "too-long": (
        {"password": "p" * 129},
        [{"field": "password", "issue": "must be at most 128 characters"}],
    ),
    "number": ({"password": 123456789012}, [{"field": "password", "issue": "is not valid"}]),
    "null": ({"password": None}, [{"field": "password", "issue": "is not valid"}]),
    "extra-field": (
        {"password": "p" * 16, "confirm_password": "p" * 16},
        [{"field": "body", "issue": "contains a field that isn't allowed"}],
    ),
    "array": ([{"password": "p" * 16}], [{"field": "body", "issue": "is not valid"}]),
}


@pytest.mark.parametrize(("body", "details"), _REJECTED.values(), ids=_REJECTED)
async def test_a_rejected_body_is_a_400_before_any_limit_or_password_work(
    deleter: AsyncClient,
    member: Member,
    hasher: CountingHasher,
    database: SecretStr,
    body: Any,
    details: list[dict[str, str]],
) -> None:
    before, verifications = await _row(database, member.user_id), hasher.verify_calls

    response = await deleter.request("DELETE", ME, json=body, headers=bearer(member.access_token))

    assert response.status_code == 400
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("VALIDATION_FAILED", details)
    assert "WWW-Authenticate" not in response.headers
    assert _limit_headers(response) == (None, None, None)  # the limiter never ran
    assert hasher.verify_calls == verifications
    assert '"confirm_password"' not in response.text
    assert await _row(database, member.user_id) == before


async def test_no_body_and_a_lone_surrogate_are_400s_without_the_value(
    deleter: AsyncClient, member: Member
) -> None:
    prefix = password(16)
    headers = {**bearer(member.access_token), "Content-Type": "application/json"}

    empty = await deleter.request("DELETE", ME, headers=bearer(member.access_token))
    surrogate = await deleter.request(
        "DELETE", ME, content='{"password": "' + prefix + '\\ud800"}', headers=headers
    )

    assert empty.json()["error"]["details"] == [{"field": "body", "issue": "is required"}]
    assert surrogate.json()["error"]["details"] == [{"field": "password", "issue": "is not valid"}]
    assert (empty.status_code, surrogate.status_code) == (400, 400)
    assert prefix not in surrogate.text


async def test_a_bad_bearer_with_a_bad_body_is_a_401(deleter: AsyncClient) -> None:
    """S7-D4: authentication runs before the body is validated."""
    response = await deleter.request(
        "DELETE", ME, json={"password": "", "email": "x"}, headers={"Authorization": "Bearer x"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert _limit_headers(response) == (None, None, None)
