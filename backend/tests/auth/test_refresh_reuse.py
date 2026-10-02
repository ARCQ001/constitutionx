"""Refresh refusals from the database, reuse detection and races — ADR 0011 (K2,
D5, D8, "Refresh rotation and reuse"); Stage 6 decisions S6-D2, S6-D3, S6-D6 to
S6-D8.

A revoked row with a successor is reuse: the family is revoked forward and the
answer is ``AUTH_SESSION_EXPIRED``. Two requests racing with one token count as
reuse, as the ADR accepts. Tokens that must name another user or an unknown
row are signed with the test run's own synthetic secret.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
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
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    SignedIn,
    execute,
    sign_in,
    stored_refresh_tokens,
    warm_database_pool,
)

PATH = "/api/v1/auth/refresh"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _refresh(client: AsyncClient, token: str) -> Response:
    return await client.post(PATH, json={"refresh_token": token})


def _code(response: Response) -> str:
    code: str = response.json()["error"]["code"]
    return code


def _jti(settings: Settings, token: str) -> uuid.UUID:
    return TokenService(settings).verify(token, TokenType.REFRESH).jti


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def _access_line(output: str) -> dict[str, Any]:
    lines = [line for line in _log_lines(output) if line["event"] == "http_request"]
    return lines[-1]


# ---------------------------------------------------- rows that do not match


async def test_an_unknown_jti_is_invalid_and_carries_no_user_id_hash(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unknown = TokenService(auth_settings).issue(signed.user_id, TokenType.REFRESH).token
    before = await stored_refresh_tokens(database)
    capsys.readouterr()

    response = await _refresh(client, unknown)

    assert (response.status_code, _code(response)) == (401, "AUTH_TOKEN_INVALID")
    assert response.headers["X-RateLimit-Limit"] == "30"  # verified, so it was counted
    assert await stored_refresh_tokens(database) == before
    assert _access_line(capsys.readouterr().out)["user_id_hash"] is None  # S6-D8


async def test_another_users_row_is_invalid(
    client: AsyncClient, signed: SignedIn, auth_settings: Settings, database: SecretStr
) -> None:
    """A signed token naming a real row but a different ``sub``."""
    now = int(time.time())
    claims = {
        "sub": str(uuid.uuid4()),
        "jti": str(_jti(auth_settings, signed.refresh_token)),
        "iat": now,
        "exp": now + 3_600,
        "type": "refresh",
    }
    forged = jwt.encode(claims, auth_settings.jwt_secret.get_secret_value(), algorithm="HS256")
    before = await stored_refresh_tokens(database)

    response = await _refresh(client, forged)

    assert (response.status_code, _code(response)) == (401, "AUTH_TOKEN_INVALID")
    assert await stored_refresh_tokens(database) == before


@pytest.mark.parametrize("column", ["issued_at", "expires_at"])
async def test_a_null_time_is_an_integrity_fault_and_an_expired_session(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
    column: str,
) -> None:
    await execute(database, update(RefreshToken).values({column: None}))
    before = await stored_refresh_tokens(database)
    capsys.readouterr()

    response = await _refresh(client, signed.refresh_token)

    assert (response.status_code, _code(response)) == (401, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before
    lines = _log_lines(capsys.readouterr().out)
    (fault,) = [line for line in lines if line["event"] == "auth_integrity_fault"]
    assert fault["user_id_hash"] == IdentifierHasher(auth_settings).user_id(signed.user_id)


# -------------------------------------------------------- revoked and reused


async def test_a_revoked_token_without_a_successor_is_expired_and_changes_nothing(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S6-D2: revoked some other way (logout, deletion): no family revocation."""
    second = (await _refresh(client, signed.refresh_token)).json()["data"]["refresh_token"]
    await execute(
        database,
        update(RefreshToken)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=RefreshToken.issued_at),
    )
    before = await stored_refresh_tokens(database)
    capsys.readouterr()

    response = await _refresh(client, second)

    assert (response.status_code, _code(response)) == (401, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before
    assert "auth_refresh_reuse_detected" not in capsys.readouterr().out


async def test_reusing_a_rotated_token_revokes_the_family_forward(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    second = (await _refresh(client, signed.refresh_token)).json()["data"]["refresh_token"]
    third = (await _refresh(client, second)).json()["data"]["refresh_token"]
    capsys.readouterr()

    reused = await _refresh(client, second)  # R2, already rotated to R3

    assert (reused.status_code, _code(reused)) == (401, "AUTH_SESSION_EXPIRED")
    rows = {row["jti"]: row for row in await stored_refresh_tokens(database)}
    assert all(row["revoked_at"] is not None for row in rows.values())  # R3 included
    third_row = rows[_jti(auth_settings, third)]
    assert third_row["replaced_by"] is None  # revoked by the reuse, not rotated
    warnings = [
        line
        for line in _log_lines(capsys.readouterr().out)
        if line["event"] == "auth_refresh_reuse_detected"
    ]
    assert [(line["level"], line["module"]) for line in warnings] == [("WARNING", "app.auth")]
    assert warnings[0]["user_id_hash"] == IdentifierHasher(auth_settings).user_id(signed.user_id)

    after = await _refresh(client, third)  # the family is gone: sign in again

    assert (after.status_code, _code(after)) == (401, "AUTH_SESSION_EXPIRED")


# --------------------------------------------------------- account status


@pytest.mark.parametrize("status", [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED])
async def test_an_account_that_is_not_active_ends_the_session_without_changes(
    client: AsyncClient, signed: SignedIn, database: SecretStr, status: UserStatus
) -> None:
    await execute(database, update(User).values(status=status))
    before = await stored_refresh_tokens(database)

    response = await _refresh(client, signed.refresh_token)

    assert (response.status_code, _code(response)) == (401, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before  # S6-D3: no state change


async def test_a_null_status_is_an_integrity_fault(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await execute(database, update(User).values(status=None))
    before = await stored_refresh_tokens(database)
    capsys.readouterr()

    response = await _refresh(client, signed.refresh_token)

    assert (response.status_code, _code(response)) == (500, "INTERNAL_ERROR")
    assert await stored_refresh_tokens(database) == before
    events = [line["event"] for line in _log_lines(capsys.readouterr().out)]
    assert "auth_integrity_fault" in events


async def test_a_missing_user_ends_the_session(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unreachable in practice — a user's tokens are deleted with it — but closed."""

    async def gone(*_: object) -> None:
        return None

    monkeypatch.setattr(AuthRepository, "find_user_by_id", gone)
    before = await stored_refresh_tokens(database)

    response = await _refresh(client, signed.refresh_token)

    assert (response.status_code, _code(response)) == (401, "AUTH_SESSION_EXPIRED")
    assert await stored_refresh_tokens(database) == before


# ---------------------------------------------------------------- races


def _statuses(responses: list[Response]) -> list[int]:
    return sorted(response.status_code for response in responses)


@pytest.mark.parametrize("racers", [2, 10])
async def test_one_token_raced_rotates_once_then_counts_as_reuse(
    app_for: AppFactory,
    auth_settings: Settings,
    client_for: ClientFactory,
    database: SecretStr,
    racers: int,
) -> None:
    """ADR 0011: two refreshes with one token count as reuse; the family ends."""
    app = app_for(auth_settings.model_copy(update={"db_pool_size": racers + 2}))
    signed = await sign_in(client_for(app), database, "Reader@Example.ORG")
    await warm_database_pool(app, racers)
    clients = [client_for(app) for _ in range(racers)]

    responses = list(
        await asyncio.gather(*(_refresh(client, signed.refresh_token) for client in clients))
    )

    assert _statuses(responses) == [200] + [401] * (racers - 1)
    assert {_code(r) for r in responses if r.status_code == 401} == {"AUTH_SESSION_EXPIRED"}
    rows = await stored_refresh_tokens(database)
    assert len(rows) == 2  # R1 and the single successor
    assert all(row["revoked_at"] is not None for row in rows)  # the successor too


async def test_ten_families_refreshed_at_once_all_rotate(
    app_for: AppFactory,
    auth_settings: Settings,
    client_for: ClientFactory,
    database: SecretStr,
) -> None:
    app = app_for(auth_settings.model_copy(update={"db_pool_size": 12}))
    families = [
        await sign_in(client_for(app), database, f"reader{i}@example.org") for i in range(10)
    ]
    await warm_database_pool(app, 10)

    responses = list(
        await asyncio.gather(
            *(_refresh(client_for(app), family.refresh_token) for family in families)
        )
    )

    assert _statuses(responses) == [200] * 10
    rows = await stored_refresh_tokens(database)
    assert len(rows) == 20
    assert sum(row["revoked_at"] is None for row in rows) == 10  # one live token per family


async def test_two_workers_racing_one_token_behave_the_same(
    app_for: AppFactory,
    auth_settings: Settings,
    client_for: ClientFactory,
    database: SecretStr,
) -> None:
    """Two app instances share PostgreSQL and Redis, as two workers would."""
    settings = auth_settings.model_copy(update={"db_pool_size": 4})
    workers: list[FastAPI] = [app_for(settings), app_for(settings)]
    signed = await sign_in(client_for(workers[0]), database, "Reader@Example.ORG")
    for worker in workers:
        await warm_database_pool(worker, 2)

    responses = list(
        await asyncio.gather(
            *(_refresh(client_for(worker), signed.refresh_token) for worker in workers)
        )
    )

    assert _statuses(responses) == [200, 401]
    rows = await stored_refresh_tokens(database)
    assert len(rows) == 2
    assert all(row["revoked_at"] is not None for row in rows)
