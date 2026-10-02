"""Registration rate limit and upstream failures — §9.6; ADR 0011 (D2, C6, C7,
B12, D12, D18); Stage 5 decisions S5-D1 and S5-D12.

3 registrations per hour per socket-peer IP, counted once the body is valid,
through the Stage 4 limiter on the suite's own Redis database. Redis or
PostgreSQL out of reach is 503 without detail, and registration never falls
back to letting requests through.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr

from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    CountingHasher,
    password,
    stored_users,
)
from tests.conftest import SilentServer
from tests.database.conftest import settings_for

PATH = "/api/v1/auth/register"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"


async def _register(client: AsyncClient, email: str) -> Response:
    return await client.post(PATH, json={"email": email, "password": password()})


def _limit_headers(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


# ------------------------------------------------------------------ the limit


async def test_three_registrations_an_hour_then_429(
    client: AsyncClient, hasher: CountingHasher, database: SecretStr
) -> None:
    allowed = [await _register(client, f"reader{i}@example.org") for i in range(3)]

    refused = await _register(client, "reader3@example.org")

    assert [r.status_code for r in allowed] == [201, 201, 201]
    assert [_limit_headers(r) for r in allowed] == [("3", "2"), ("3", "1"), ("3", "0")]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(refused.headers["Retry-After"]) <= 3_600
    assert _limit_headers(refused) == ("3", "0")
    assert 1 <= int(refused.headers["X-RateLimit-Reset"]) <= 3_600
    assert hasher.hash_calls == 3  # the refused request did no Argon2 work
    assert len(await stored_users(database)) == 3


async def test_malformed_requests_do_not_consume_the_quota(client: AsyncClient) -> None:
    for _ in range(5):
        rejected = await client.post(PATH, json={"email": "not-an-email", "password": password()})
        assert rejected.status_code == 400
        assert "X-RateLimit-Remaining" not in rejected.headers

    statuses = [(await _register(client, f"reader{i}@example.org")).status_code for i in range(4)]

    assert statuses == [201, 201, 201, 429]


async def test_duplicate_registrations_consume_the_quota(client: AsyncClient) -> None:
    first = await _register(client, "reader@example.org")
    duplicates = [await _register(client, "READER@example.org") for _ in range(2)]

    refused = await _register(client, "someone.new@example.org")

    assert first.status_code == 201
    assert [(d.status_code, _limit_headers(d)) for d in duplicates] == [
        (409, ("3", "1")),
        (409, ("3", "0")),
    ]
    assert refused.status_code == 429


async def test_the_limit_is_per_socket_peer_whatever_the_headers_say(
    app: FastAPI, client_for: ClientFactory
) -> None:
    first, second = client_for(app, "198.51.100.1"), client_for(app, "198.51.100.2")
    for i in range(3):
        await _register(first, f"first{i}@example.org")

    spoofed = await first.post(
        PATH,
        json={"email": "first3@example.org", "password": password()},
        headers={
            "X-Forwarded-For": "192.0.2.77",
            "X-Real-IP": "192.0.2.78",
            "Forwarded": "for=192.0.2.79",
        },
    )
    other_peer = await _register(second, "second0@example.org")

    assert spoofed.status_code == 429  # D2: forwarding headers are never read
    assert other_peer.status_code == 201


@dataclass
class _Clock:
    now_ms: int = 1_700_000_000_000

    def __call__(self) -> int:
        return self.now_ms


async def test_the_window_follows_the_limiters_clock(
    app: FastAPI, client: AsyncClient, auth_settings: Settings
) -> None:
    clock = _Clock()
    app.state.rate_limiter = RateLimiter(auth_settings, app.state.redis, clock=clock)
    for i in range(3):
        await _register(client, f"reader{i}@example.org")
    assert (await _register(client, "reader3@example.org")).status_code == 429

    clock.now_ms += 3_600_000  # the three requests leave the one-hour window

    assert (await _register(client, "reader3@example.org")).status_code == 201


# ---------------------------------------------------------- failing closed


def _assert_unavailable(response: Response) -> None:
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "UPSTREAM_UNAVAILABLE"
    assert error["message"] == (
        "The learning service is temporarily unavailable. Please try again shortly."
    )
    for detail in ("redis", "Redis", "postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text


@pytest.mark.parametrize("attempt", range(3))
async def test_redis_out_of_reach_fails_closed(
    app_for: AppFactory,
    client_for: ClientFactory,
    database: SecretStr,
    attempt: int,
) -> None:
    app = app_for(settings_for(database, REFUSED_REDIS_URL))
    counting = CountingHasher()
    app.state.password_hasher = counting

    response = await _register(client_for(app), f"reader{attempt}@example.org")

    _assert_unavailable(response)
    assert "X-RateLimit-Limit" not in response.headers  # the limiter never decided
    assert counting.hash_calls == 0  # nothing ran past the limiter
    assert await stored_users(database) == []  # never let through


async def test_a_silent_redis_is_503_after_one_attempt(
    app_for: AppFactory,
    client_for: ClientFactory,
    database: SecretStr,
    silent_server: SilentServer,
) -> None:
    app = app_for(settings_for(database, f"redis://127.0.0.1:{silent_server.port}/15"))

    response = await _register(client_for(app), "reader@example.org")

    _assert_unavailable(response)
    assert len(silent_server.accepted) == 1  # no retry
    assert await stored_users(database) == []


async def test_postgresql_out_of_reach_is_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    owned_redis: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = app_for(settings_for(REFUSED_DSN, owned_redis))

    response = await _register(client_for(app), "reader@example.org")

    _assert_unavailable(response)
    assert _limit_headers(response) == ("3", "2")  # the limiter ran first (C6)
    output = capsys.readouterr().out
    assert "nobody-here" not in output
    assert "no_such_database" not in output
