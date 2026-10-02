"""Sign-in limits, races and failures — §9.6; ADR 0011 (D1, D2, C6, C7, B12,
D12, D18); Stage 5 decisions S5-D2, S5-D10, S5-D12.

5 per minute and 20 per hour per socket-peer IP + account, counted before the
credentials are checked, through the Stage 4 limiter on the suite's own Redis
database. Every sign-in write commits together or not at all.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest
from argon2 import PasswordHasher as Argon2Hasher
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    CountingHasher,
    password,
    seed_account,
    stored_refresh_tokens,
    stored_users,
)
from tests.conftest import SilentServer
from tests.database.conftest import settings_for

PATH = "/api/v1/auth/login"
EMAIL = "Reader@Example.ORG"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"


@pytest.fixture
async def secret(database: SecretStr) -> str:
    """The password of an active account at ``EMAIL``."""
    value = password(20)
    await seed_account(database, email=EMAIL, password_hash=await PasswordHasher().hash(value))
    return value


async def _login(client: AsyncClient, email: str, secret: str) -> Response:
    return await client.post(PATH, json={"email": email, "password": secret})


def _remaining(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


# ---------------------------------------------------------------- the limit


async def test_five_attempts_a_minute_then_429_whatever_the_password(
    client: AsyncClient, hasher: CountingHasher, secret: str
) -> None:
    wrong = [await _login(client, EMAIL, password()) for _ in range(5)]
    verifications = hasher.verify_calls

    refused = await _login(client, EMAIL, secret)  # even the right password

    assert [r.status_code for r in wrong] == [401] * 5
    assert [_remaining(r) for r in wrong] == [("5", str(n)) for n in (4, 3, 2, 1, 0)]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert _remaining(refused) == ("5", "0")
    assert hasher.verify_calls == verifications  # refused before any credential work


async def test_unknown_emails_count_against_their_own_bucket(client: AsyncClient) -> None:
    statuses = [
        (await _login(client, "nobody@example.org", password())).status_code for _ in range(6)
    ]

    assert statuses == [401] * 5 + [429]


@dataclass
class _Clock:
    now_ms: int = 1_700_000_000_000

    def __call__(self) -> int:
        return self.now_ms


async def test_twenty_an_hour_across_minutes(
    app: FastAPI, client: AsyncClient, auth_settings: Settings, secret: str
) -> None:
    clock = _Clock()
    app.state.rate_limiter = RateLimiter(auth_settings, app.state.redis, clock=clock)
    for minute in range(4):
        clock.now_ms = 1_700_000_000_000 + minute * 60_000
        assert [(await _login(client, EMAIL, secret)).status_code for _ in range(5)] == [200] * 5

    clock.now_ms = 1_700_000_000_000 + 240_000  # the minute window is empty again
    refused = await _login(client, EMAIL, secret)

    assert refused.status_code == 429
    assert _remaining(refused) == ("20", "0")
    assert refused.headers["Retry-After"] == "3360"


async def test_the_bucket_is_ip_plus_account_casing_and_padding_included(
    app: FastAPI, client_for: ClientFactory, secret: str
) -> None:
    first, second = client_for(app, "198.51.100.1"), client_for(app, "198.51.100.2")
    variants = [EMAIL, EMAIL.lower(), f"  {EMAIL.upper()} ", f"\t{EMAIL}", EMAIL.swapcase()]
    for variant in variants:
        assert (await _login(first, variant, secret)).status_code == 200

    same_account = await _login(first, EMAIL, secret)
    spoofed = await first.post(
        PATH,
        json={"email": EMAIL, "password": secret},
        headers={"X-Forwarded-For": "192.0.2.9", "X-Real-IP": "192.0.2.9"},
    )
    other_account = await _login(first, "someone.else@example.org", password())
    other_peer = await _login(second, EMAIL, secret)

    assert same_account.status_code == 429  # one bucket for every spelling
    assert spoofed.status_code == 429  # D2: forwarding headers are never read
    assert other_account.status_code == 401  # a separate account bucket
    assert other_peer.status_code == 200  # a separate IP bucket


async def test_malformed_requests_do_not_consume_the_quota(
    client: AsyncClient, secret: str
) -> None:
    for _ in range(6):
        assert (await client.post(PATH, json={"email": EMAIL, "password": ""})).status_code == 400

    statuses = [(await _login(client, EMAIL, secret)).status_code for _ in range(6)]

    assert statuses == [200] * 5 + [429]


# --------------------------------------------------------------- concurrency


async def test_twenty_simultaneous_sign_ins_let_exactly_five_through(
    app_for: AppFactory,
    auth_settings: Settings,
    client_for: ClientFactory,
    database: SecretStr,
    secret: str,
) -> None:
    """Two app instances stand in for two workers: they share Redis and PostgreSQL."""
    settings = auth_settings.model_copy(update={"db_pool_size": 12})
    workers = [app_for(settings), app_for(settings)]
    clients = [client_for(worker) for worker in workers]

    responses = await asyncio.gather(*(_login(clients[i % 2], EMAIL, secret) for i in range(20)))

    statuses = [response.status_code for response in responses]
    assert (statuses.count(200), statuses.count(429)) == (5, 15)
    jtis = {row["jti"] for row in await stored_refresh_tokens(database)}
    assert len(jtis) == 5


# ------------------------------------------------------------ atomic writes


async def test_a_failed_commit_leaves_no_sign_in_behind(
    client: AsyncClient, database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Token row, last login and rehash are one transaction: none survives a failed commit."""
    value = password(20)
    older = Argon2Hasher(time_cost=1, memory_cost=19_456, parallelism=1).hash(value)
    await seed_account(database, email="rehash.me@example.org", password_hash=older)

    async def failing_commit(_: AsyncSession) -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    response = await _login(client, "rehash.me@example.org", value)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "access_token" not in response.text
    assert await stored_refresh_tokens(database) == []
    (user,) = await stored_users(database)
    assert (user["password_hash"], user["last_login_at"]) == (older, None)


# ---------------------------------------------------------- failing closed


def _assert_unavailable(response: Response) -> None:
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    for detail in ("redis", "Redis", "postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text


async def test_redis_out_of_reach_fails_closed_before_any_credential_work(
    app_for: AppFactory, client_for: ClientFactory, database: SecretStr, secret: str
) -> None:
    app = app_for(settings_for(database, REFUSED_REDIS_URL))
    counting = CountingHasher()
    app.state.password_hasher = counting

    responses = [await _login(client_for(app), EMAIL, secret) for _ in range(3)]

    for response in responses:
        _assert_unavailable(response)
        assert "X-RateLimit-Limit" not in response.headers
    assert counting.verify_calls == 0  # never checked, never let through
    assert await stored_refresh_tokens(database) == []


async def test_a_silent_redis_is_503_after_one_attempt(
    app_for: AppFactory,
    client_for: ClientFactory,
    database: SecretStr,
    silent_server: SilentServer,
    secret: str,
) -> None:
    app = app_for(settings_for(database, f"redis://127.0.0.1:{silent_server.port}/15"))

    _assert_unavailable(await _login(client_for(app), EMAIL, secret))
    assert len(silent_server.accepted) == 1  # no retry


async def test_postgresql_out_of_reach_is_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    owned_redis: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = app_for(settings_for(REFUSED_DSN, owned_redis))

    response = await _login(client_for(app), EMAIL, password())

    _assert_unavailable(response)
    assert _remaining(response) == ("5", "4")  # the limiter ran first (C6)
    output = capsys.readouterr().out
    assert "nobody-here" not in output
    assert "no_such_database" not in output
