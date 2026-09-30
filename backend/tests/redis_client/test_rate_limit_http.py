"""The rate limiter through HTTP — §9.3, §9.6; ADR 0011 (C6, D2, B12); Stage 4
S4-D3, S4-D4, S4-D7, S4-D8 and C2.

No endpoint uses the limiter yet (S4-D7), so probe routes defined only in this
module call it the way login will: after input validation, before any
credential check. They run the whole middleware stack against the suite's own
Redis database and the real application clock.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.rate_limit import RateLimiter
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app
from tests.conftest import PLACEHOLDER_DSN
from tests.database.conftest import settings_for

EMAIL = "reader@example.org"
RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
REFUSED_URL = "redis://127.0.0.1:9/15"


def _limiter(request: Request) -> RateLimiter:
    """The limiter of the app built in ``_serve``, over that app's Redis client."""
    limiter: RateLimiter = request.app.state.probe_limiter
    return limiter


# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(_limiter)]

_probe = APIRouter()


@_probe.get("/probe/login")
async def login(request: Request, limits: Limiter, email: str = Query()) -> dict[str, str]:
    await limits.check_login(request, email)
    return {"status": "ok"}


@_probe.get("/probe/login-refused")
async def login_refused(request: Request, limits: Limiter, email: str = Query()) -> None:
    # The limiter admitted the attempt; the credential check then failed.
    await limits.check_login(request, email)
    raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)


@_probe.get("/probe/register")
async def register(request: Request, limits: Limiter) -> dict[str, str]:
    await limits.check_register(request)
    return {"status": "ok"}


async def _serve(settings: Settings) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(settings)
    app.state.probe_limiter = RateLimiter(settings, app.state.redis)
    app.include_router(_probe)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as http:
            yield http
    finally:
        await app.state.redis.close()


@pytest.fixture
async def probe(owned_redis: SecretStr) -> AsyncIterator[AsyncClient]:
    async for http in _serve(settings_for(PLACEHOLDER_DSN, owned_redis)):
        yield http


def _rate_headers(response: Response) -> tuple[str | None, ...]:
    return tuple(response.headers.get(name) for name in RATE_LIMIT_HEADERS)


# ------------------------------------------------------------- headers (C6)


async def test_a_first_login_carries_limit_5_remaining_4_reset_60(probe: AsyncClient) -> None:
    """C2 on a real Redis and the real clock."""
    response = await probe.get("/probe/login", params={"email": EMAIL})

    assert response.status_code == 200
    assert _rate_headers(response) == ("5", "4", "60")


async def test_a_4xx_after_the_limiter_ran_carries_the_headers(probe: AsyncClient) -> None:
    first = await probe.get("/probe/login-refused", params={"email": EMAIL})
    second = await probe.get("/probe/login-refused", params={"email": EMAIL})

    assert (first.status_code, second.status_code) == (401, 401)
    assert _rate_headers(first)[:2] == ("5", "4")
    assert _rate_headers(second)[:2] == ("5", "3")


async def test_the_complete_429(probe: AsyncClient) -> None:
    for _ in range(5):
        assert (await probe.get("/probe/login", params={"email": EMAIL})).status_code == 200

    response = await probe.get("/probe/login", params={"email": EMAIL})

    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "RATE_LIMITED"
    assert error["message"] == "You've made a lot of requests. Please wait a moment and try again."
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert _rate_headers(response)[:2] == ("5", "0")
    assert 1 <= int(response.headers["X-RateLimit-Reset"]) <= 60
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


async def test_register_is_limited_per_ip(probe: AsyncClient) -> None:
    statuses = [(await probe.get("/probe/register")).status_code for _ in range(4)]

    assert statuses == [200, 200, 200, 429]


async def test_spoofed_forwarding_headers_do_not_change_the_bucket(probe: AsyncClient) -> None:
    """D2: the socket peer alone; every spoofed address lands in one bucket."""
    statuses = []
    for i in range(6):
        spoofed = {
            "X-Forwarded-For": f"198.51.100.{i}",
            "X-Real-IP": f"198.51.100.{i}",
            "Forwarded": f"for=198.51.100.{i}",
        }
        response = await probe.get("/probe/login", params={"email": EMAIL}, headers=spoofed)
        statuses.append(response.status_code)

    assert statuses == [200] * 5 + [429]


async def test_a_request_the_limiter_did_not_see_has_no_headers(probe: AsyncClient) -> None:
    response = await probe.get("/api/v1/health/live")

    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)


# ------------------------------------------------------------------ logging


async def test_a_refusal_logs_the_group_and_code_but_no_identifier(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    for _ in range(6):
        await probe.get("/probe/login", params={"email": EMAIL})

    output = capsys.readouterr().out
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    refusals = [line for line in lines if line["event"] == "rate_limit_exceeded"]
    assert len(refusals) == 1
    assert refusals[0]["level"] == "WARNING"
    assert refusals[0]["module"] == "app.rate_limit.login"
    access = [line for line in lines if line["event"] == "http_request"]
    assert access[-1]["status_code"] == 429
    assert access[-1]["error_code"] == "RATE_LIMITED"
    for raw in (EMAIL, "reader", "127.0.0.1", "cx:rl", "redis://"):
        assert raw not in output


# ------------------------------------------------- disabled and failing


async def test_disabled_mode_adds_no_headers_and_needs_no_redis() -> None:
    settings = settings_for(PLACEHOLDER_DSN, REFUSED_URL).model_copy(
        update={"rate_limit_enabled": False}
    )
    async for http in _serve(settings):
        responses = [await http.get("/probe/login", params={"email": EMAIL}) for _ in range(7)]

    assert [r.status_code for r in responses] == [200] * 7
    assert not any(name in r.headers for r in responses for name in RATE_LIMIT_HEADERS)


async def test_redis_down_is_503_without_rate_limit_headers() -> None:
    async for http in _serve(settings_for(PLACEHOLDER_DSN, REFUSED_URL)):
        response = await http.get("/probe/login", params={"email": EMAIL})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)
    assert "Retry-After" not in response.headers
