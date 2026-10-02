"""``DELETE /api/v1/auth/me`` — the sign-in limit. §9.6; ADR 0011 (D1, D2, D18,
C6, B12); Stage 8 decisions S8-D6 and S8-D14.

A deletion request counts against the account's sign-in limit — 5 per minute
and 20 per hour per socket-peer IP + account — before its password is checked,
whatever the password. Sign-ins and deletion requests share the one window.
Deletion requests come from their own peer address, so the sign-in that set
an account up does not show in their counts.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from tests.auth.conftest import (
    ClientFactory,
    CountingHasher,
    bearer,
    execute,
    password,
    seed_account,
)

ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"
DELETING_PEER = "198.51.100.23"


@dataclass(frozen=True)
class Member:
    """An active account, signed in through the real login endpoint."""

    user_id: uuid.UUID
    email: str
    secret: str = field(repr=False)
    access_token: str = field(repr=False)


async def _member(client: AsyncClient, database: SecretStr, email: str) -> Member:
    secret = password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    response = await client.post(LOGIN, json={"email": email, "password": secret})
    assert response.status_code == 200
    return Member(user_id, email, secret, response.json()["data"]["access_token"])


@pytest.fixture
async def member(client: AsyncClient, database: SecretStr) -> Member:
    return await _member(client, database, "Reader@Example.ORG")


@pytest.fixture
def deleter(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(app, DELETING_PEER)


async def _delete(client: AsyncClient, token: str, secret: Any, **headers: str) -> Response:
    return await client.request(
        "DELETE", ME, json={"password": secret}, headers={**bearer(token), **headers}
    )


async def _login(client: AsyncClient, email: str, secret: str) -> Response:
    return await client.post(LOGIN, json={"email": email, "password": secret})


def _counts(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


async def _status(database: SecretStr, user_id: uuid.UUID) -> UserStatus | None:
    (row,) = await execute(database, select(User.status).where(User.id == user_id))
    status: UserStatus | None = row["status"]
    return status


# ---------------------------------------------------------------- the limit


async def test_five_a_minute_whatever_the_password_then_429_before_any_password_work(
    deleter: AsyncClient, member: Member, hasher: CountingHasher, database: SecretStr
) -> None:
    verifications = hasher.verify_calls

    wrong = [await _delete(deleter, member.access_token, password()) for _ in range(5)]
    refused = await _delete(deleter, member.access_token, member.secret)  # even the right one

    assert [response.status_code for response in wrong] == [401] * 5
    assert [_counts(response) for response in wrong] == [("5", str(n)) for n in (4, 3, 2, 1, 0)]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert _counts(refused) == ("5", "0")
    assert "WWW-Authenticate" not in refused.headers  # a 429 names no scheme
    assert hasher.verify_calls == verifications + 5  # none for the refused request
    assert await _status(database, member.user_id) is UserStatus.ACTIVE


async def test_sign_ins_and_deletion_requests_share_one_window(
    deleter: AsyncClient, member: Member
) -> None:
    for _ in range(2):
        assert (await _login(deleter, member.email, password())).status_code == 401
    for _ in range(3):
        assert (await _delete(deleter, member.access_token, password())).status_code == 401

    sign_in = await _login(deleter, member.email, member.secret)
    deletion = await _delete(deleter, member.access_token, member.secret)

    assert (sign_in.status_code, deletion.status_code) == (429, 429)


@dataclass
class _Clock:
    START = 1_700_000_000_000
    now_ms: int = START

    def __call__(self) -> int:
        return self.now_ms


async def test_twenty_an_hour_across_minutes(
    app: FastAPI, deleter: AsyncClient, member: Member, auth_settings: Settings
) -> None:
    """D18: the limiter's own clock moves; the access token stays valid in real time."""
    clock = _Clock()
    app.state.rate_limiter = RateLimiter(auth_settings, app.state.redis, clock=clock)
    for minute in range(4):
        clock.now_ms = _Clock.START + minute * 60_000
        statuses = [
            (await _delete(deleter, member.access_token, password())).status_code for _ in range(5)
        ]
        assert statuses == [401] * 5

    clock.now_ms = _Clock.START + 240_000  # the minute window is empty again
    refused = await _delete(deleter, member.access_token, member.secret)

    assert refused.status_code == 429
    assert _counts(refused) == ("20", "0")
    assert refused.headers["Retry-After"] == "3360"


async def test_the_window_is_per_ip_and_account(
    app: FastAPI,
    client: AsyncClient,
    client_for: ClientFactory,
    deleter: AsyncClient,
    member: Member,
    database: SecretStr,
) -> None:
    other = await _member(client, database, "someone.else@example.org")
    for _ in range(5):
        assert (await _delete(deleter, member.access_token, password())).status_code == 401

    same = await _delete(deleter, member.access_token, password())
    spoofed = await _delete(
        deleter, member.access_token, password(), **{"X-Forwarded-For": "192.0.2.9"}
    )
    other_peer = await _delete(client_for(app, "198.51.100.99"), member.access_token, password())
    other_account = await _delete(deleter, other.access_token, password())

    assert (same.status_code, spoofed.status_code) == (429, 429)  # D2: no forwarded headers
    assert (other_peer.status_code, _counts(other_peer)) == (401, ("5", "4"))
    assert (other_account.status_code, _counts(other_account)) == (401, ("5", "4"))


async def test_rejected_bodies_and_bearers_use_no_attempts(
    deleter: AsyncClient, member: Member
) -> None:
    for _ in range(6):
        invalid = await _delete(deleter, member.access_token, "")
        unauthenticated = await _delete(deleter, "not-a-jwt", member.secret)
        assert (invalid.status_code, unauthenticated.status_code) == (400, 401)
        assert _counts(invalid) == _counts(unauthenticated) == (None, None)

    statuses = [
        (await _delete(deleter, member.access_token, password())).status_code for _ in range(6)
    ]

    assert statuses == [401] * 5 + [429]  # the whole quota was still there


async def test_a_successful_request_used_one_attempt(
    deleter: AsyncClient, member: Member, database: SecretStr
) -> None:
    for _ in range(4):
        assert (await _delete(deleter, member.access_token, password())).status_code == 401

    accepted = await _delete(deleter, member.access_token, member.secret)
    sign_in = await _login(deleter, member.email, member.secret)

    assert (accepted.status_code, _counts(accepted)) == (202, ("5", "0"))
    assert sign_in.status_code == 429
    assert await _status(database, member.user_id) is UserStatus.DELETION_REQUESTED
