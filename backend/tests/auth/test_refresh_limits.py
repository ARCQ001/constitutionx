"""Refresh limit, failures, transactions and logs — §9.6; ADR 0011 (B12, C6, C7,
D12); Stage 6 decisions S6-D8, S6-D9.

30 refreshes per hour per user (the verified ``sub``), counted after the token
verifies and before the database. Redis or PostgreSQL out of reach is 503; a
failed commit leaves no rotation behind; nothing identifying is logged.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.identifiers import IdentifierHasher
from app.core.tokens import TokenService, TokenType
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    SignedIn,
    sign_in,
    stored_refresh_tokens,
)
from tests.conftest import SilentServer
from tests.database.conftest import settings_for

PATH = "/api/v1/auth/refresh"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"
USER_AGENT = "ConstitutionX/1.0 (unique-" + uuid.uuid4().hex + ")"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _refresh(client: AsyncClient, token: str) -> Response:
    return await client.post(
        PATH, json={"refresh_token": token}, headers={"User-Agent": USER_AGENT}
    )


def _limit(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


def _assert_unavailable(response: Response) -> None:
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    for detail in ("redis", "Redis", "postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text


# ----------------------------------------------------------------- the limit


async def test_thirty_refreshes_an_hour_per_user_then_429(
    client: AsyncClient, signed: SignedIn, database: SecretStr
) -> None:
    token = signed.refresh_token
    remaining = []
    for _ in range(30):
        response = await _refresh(client, token)
        assert response.status_code == 200
        remaining.append(_limit(response))
        token = response.json()["data"]["refresh_token"]
    rows_before = await stored_refresh_tokens(database)

    refused = await _refresh(client, token)

    assert remaining == [("30", str(n)) for n in range(29, -1, -1)]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(refused.headers["Retry-After"]) <= 3_600
    assert _limit(refused) == ("30", "0")
    assert await stored_refresh_tokens(database) == rows_before  # refused before the database


async def test_the_limit_is_per_user(
    app: FastAPI, client_for: ClientFactory, database: SecretStr
) -> None:
    first = await sign_in(client_for(app), database, "first@example.org")
    second = await sign_in(client_for(app), database, "second@example.org")
    token = first.refresh_token
    for _ in range(30):
        token = (await _refresh(client_for(app), token)).json()["data"]["refresh_token"]

    assert (await _refresh(client_for(app), token)).status_code == 429
    other = await _refresh(client_for(app), second.refresh_token)
    assert (other.status_code, _limit(other)) == (200, ("30", "29"))


async def test_tokens_that_do_not_verify_are_not_counted(
    client: AsyncClient, signed: SignedIn
) -> None:
    for _ in range(40):
        rejected = await _refresh(client, "not-a-jwt")
        assert rejected.status_code == 401
        assert "X-RateLimit-Limit" not in rejected.headers

    response = await _refresh(client, signed.refresh_token)

    assert (response.status_code, _limit(response)) == (200, ("30", "29"))


# ----------------------------------------------------------- failing closed


async def test_redis_out_of_reach_is_503_before_the_database(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    database: SecretStr,
) -> None:
    before = await stored_refresh_tokens(database)
    app = app_for(settings_for(database, REFUSED_REDIS_URL))

    responses = [await _refresh(client_for(app), signed.refresh_token) for _ in range(3)]

    for response in responses:
        _assert_unavailable(response)
        assert "X-RateLimit-Limit" not in response.headers
    assert await stored_refresh_tokens(database) == before  # never rotated, never let through


async def test_a_silent_redis_is_503_after_one_attempt(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    database: SecretStr,
    silent_server: SilentServer,
) -> None:
    app = app_for(settings_for(database, f"redis://127.0.0.1:{silent_server.port}/15"))

    _assert_unavailable(await _refresh(client_for(app), signed.refresh_token))
    assert len(silent_server.accepted) == 1  # no retry


async def test_postgresql_out_of_reach_is_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    owned_redis: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = app_for(settings_for(REFUSED_DSN, owned_redis))
    token = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.REFRESH).token

    response = await _refresh(client_for(app), token)

    _assert_unavailable(response)
    assert _limit(response) == ("30", "29")  # verified and counted, then the database failed
    output = capsys.readouterr().out
    assert "nobody-here" not in output
    assert "no_such_database" not in output


# ------------------------------------------------------------ transactions


async def test_a_failed_commit_leaves_no_rotation_behind(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = await stored_refresh_tokens(database)

    async def failing_commit(_: AsyncSession) -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    response = await _refresh(client, signed.refresh_token)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "refresh_token" not in response.text
    assert await stored_refresh_tokens(database) == before  # no R2; R1 still live


# -------------------------------------------------------------------- logs


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


async def test_the_logs_carry_no_token_jti_user_id_email_or_user_agent(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tokens = TokenService(auth_settings)
    capsys.readouterr()

    rotated = (await _refresh(client, signed.refresh_token)).json()["data"]
    await _refresh(client, signed.refresh_token)  # reuse
    await _refresh(client, "not-a-jwt")

    output = capsys.readouterr().out
    first = tokens.verify(signed.refresh_token, TokenType.REFRESH)
    second = tokens.verify(rotated["refresh_token"], TokenType.REFRESH)
    for private in (
        signed.refresh_token,
        signed.access_token,
        rotated["refresh_token"],
        rotated["access_token"],
        str(first.jti),
        first.jti.hex,
        str(second.jti),
        str(signed.user_id),
        signed.user_id.hex,
        signed.email,
        signed.email.lower(),
        USER_AGENT,
    ):
        assert private not in output
    access = [line for line in _log_lines(output) if line["event"] == "http_request"]
    expected = IdentifierHasher(auth_settings).user_id(signed.user_id)
    assert [line["user_id_hash"] for line in access] == [expected, expected, None]
