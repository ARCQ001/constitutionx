"""``GET`` and ``PATCH /api/v1/auth/me`` — bearer refusals, ordering, upstream
and integrity failures, and logs. ADR 0011 (C7, C8, K2, B12, D5, D8, D12);
Stage 7 decisions S7-D3, S7-D4, S7-D12, S7-D14; Stage 8 S8-D2, S8-D4, S8-D5.

Every bearer 401 carries exactly ``WWW-Authenticate: Bearer``; no 400, 500 or
503 does. A refused or failed PATCH writes nothing. Each HTTP test runs both
methods; the challenge helper's own contract is checked directly at the end.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from typing import Any

import jwt
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.dependencies import BEARER_CHALLENGE, bearer_challenge
from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    SignedIn,
    bearer,
    execute,
    sign_in,
)
from tests.database.conftest import settings_for

ME = "/api/v1/auth/me"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"
METHODS = ["GET", "PATCH"]
NEW_NAME = "Reader Two"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "Reader@Example.ORG")


async def _call(client: AsyncClient, method: str, headers: Any) -> Response:
    if method == "GET":
        return await client.get(ME, headers=headers)
    return await client.patch(ME, json={"display_name": NEW_NAME}, headers=headers)


async def _row(database: SecretStr, user_id: uuid.UUID) -> dict[str, Any]:
    (row,) = await execute(database, select(User.__table__).where(User.id == user_id))
    return row


def _access(settings: Settings, token: str) -> TokenClaims:
    return TokenService(settings).verify(token, TokenType.ACCESS)


def _assert_challenged(response: Response, code: str) -> None:
    assert response.status_code == 401
    error = response.json()["error"]
    assert (error["code"], error["details"]) == (code, [])
    assert response.headers["WWW-Authenticate"] == "Bearer"  # exactly; no error= (S7-D12)


def _assert_unchallenged(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "WWW-Authenticate" not in response.headers


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


# ------------------------------------------------------- bearer refusals


def _forged(settings: Settings, signed: SignedIn) -> str:
    now = int(time.time())
    claims = {"sub": str(signed.user_id), "jti": str(uuid.uuid4()), "type": "access"}
    return jwt.encode({**claims, "iat": now, "exp": now + 600}, secrets.token_urlsafe(48))


def _expired(settings: Settings, signed: SignedIn) -> str:
    issuer = TokenService(settings, clock=lambda: int(time.time()) - 3_600)
    return issuer.issue(signed.user_id, TokenType.ACCESS).token


#: Each: the headers sent, and the code of the 401. None of these verifies.
_UNVERIFIED: dict[str, tuple[Any, str]] = {
    "bad-signature": (lambda s, i: bearer(_forged(s, i)), "AUTH_TOKEN_INVALID"),
    "expired": (lambda s, i: bearer(_expired(s, i)), "AUTH_SESSION_EXPIRED"),
    "refresh-as-access": (lambda _s, i: bearer(i.refresh_token), "AUTH_TOKEN_INVALID"),
    "malformed": (lambda _s, _i: {"Authorization": "Bearer"}, "AUTH_TOKEN_INVALID"),
    "wrong-scheme": (
        lambda _s, i: {"Authorization": f"Basic {i.access_token}"},
        "AUTH_TOKEN_INVALID",
    ),
    "duplicate": (
        lambda _s, i: [("Authorization", f"Bearer {i.access_token}")] * 2,
        "AUTH_TOKEN_INVALID",
    ),
    "missing": (lambda _s, _i: {}, "AUTH_TOKEN_INVALID"),
}


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(("headers", "code"), _UNVERIFIED.values(), ids=_UNVERIFIED)
async def test_a_bearer_refusal_is_a_401_with_the_exact_challenge(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    method: str,
    headers: Any,
    code: str,
) -> None:
    before = await _row(database, signed.user_id)

    _assert_challenged(await _call(client, method, headers(auth_settings, signed)), code)
    assert await _row(database, signed.user_id) == before


@pytest.fixture
def unreachable(app_for: AppFactory, client_for: ClientFactory) -> AsyncClient:
    """An app whose Redis and PostgreSQL are both out of reach: any use is a 503."""
    return client_for(app_for(settings_for(REFUSED_DSN, REFUSED_REDIS_URL)))


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(("headers", "code"), _UNVERIFIED.values(), ids=_UNVERIFIED)
async def test_a_token_that_does_not_verify_touches_neither_redis_nor_postgresql(
    unreachable: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    method: str,
    headers: Any,
    code: str,
) -> None:
    response = await _call(unreachable, method, headers(auth_settings, signed))

    _assert_challenged(response, code)  # a 503 would mean an upstream was used


@pytest.mark.parametrize("target", ["working", "unreachable"])
async def test_a_bad_bearer_with_a_bad_body_is_a_401_not_a_400(
    client: AsyncClient, unreachable: AsyncClient, target: str
) -> None:
    """S7-D4: authentication runs before the body is validated."""
    caller = client if target == "working" else unreachable
    body = {"email": "x@example.test", "display_name": 5}

    response = await caller.patch(ME, json=body, headers={"Authorization": "Bearer x"})

    _assert_challenged(response, "AUTH_TOKEN_INVALID")


@pytest.mark.parametrize("method", METHODS)
async def test_a_denylisted_token_is_a_401(
    app: FastAPI,
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    method: str,
) -> None:
    await AccessTokenDenylist(app.state.redis).revoke(_access(auth_settings, signed.access_token))
    before = await _row(database, signed.user_id)

    response = await _call(client, method, bearer(signed.access_token))

    _assert_challenged(response, "AUTH_SESSION_EXPIRED")
    assert await _row(database, signed.user_id) == before


@pytest.mark.parametrize("method", METHODS)
async def test_a_token_whose_account_is_gone_is_a_401(
    client: AsyncClient, auth_settings: Settings, method: str
) -> None:
    orphan = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token

    _assert_challenged(await _call(client, method, bearer(orphan)), "AUTH_SESSION_EXPIRED")


# --------------------------------------------------- the account's state


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("status", [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED])
async def test_an_account_that_is_not_active_is_a_401_and_nothing_is_written(
    client: AsyncClient, signed: SignedIn, database: SecretStr, status: UserStatus, method: str
) -> None:
    await execute(database, update(User).values(status=status))
    before = await _row(database, signed.user_id)

    response = await _call(client, method, bearer(signed.access_token))

    _assert_challenged(response, "AUTH_SESSION_EXPIRED")
    assert await _row(database, signed.user_id) == before


@pytest.mark.parametrize("method", METHODS)
async def test_a_null_status_is_a_500_without_a_challenge(
    client: AsyncClient, signed: SignedIn, database: SecretStr, method: str
) -> None:
    """D8: an integrity fault, never read as active."""
    await execute(database, update(User).values(status=None))
    before = await _row(database, signed.user_id)

    response = await _call(client, method, bearer(signed.access_token))

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert await _row(database, signed.user_id) == before


@pytest.mark.parametrize("method", METHODS)
async def test_a_null_offset_is_a_500_and_a_patch_keeps_nothing(
    client: AsyncClient, signed: SignedIn, database: SecretStr, method: str
) -> None:
    """D8, C9: the profile cannot carry it; the update is not committed."""
    await execute(database, update(User).values(timezone_offset_minutes=None))
    before = await _row(database, signed.user_id)

    response = await _call(client, method, bearer(signed.access_token))

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert NEW_NAME not in response.text
    assert await _row(database, signed.user_id) == before


# ------------------------------------------------------------- upstreams


@pytest.mark.parametrize("method", METHODS)
async def test_redis_out_of_reach_is_a_503_before_the_database(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    reached: list[str] = []

    async def spy(*_args: object) -> None:
        reached.append("database")

    monkeypatch.setattr(AuthRepository, "find_user_by_id", spy)
    monkeypatch.setattr(AuthRepository, "update_profile", spy)
    before = await _row(database, signed.user_id)
    caller = client_for(app_for(settings_for(database, REFUSED_REDIS_URL)))

    response = await _call(caller, method, bearer(signed.access_token))

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    assert reached == []  # the denylist is checked first, and failed closed
    assert await _row(database, signed.user_id) == before


@pytest.mark.parametrize("method", METHODS)
async def test_postgresql_out_of_reach_is_a_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    auth_settings: Settings,
    owned_redis: SecretStr,
    method: str,
) -> None:
    caller = client_for(app_for(settings_for(REFUSED_DSN, owned_redis)))
    token = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token

    response = await _call(caller, method, bearer(token))

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    for detail in ("postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text


async def test_a_failed_commit_is_a_500_and_nothing_is_kept(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_commit(_: AsyncSession) -> None:
        raise RuntimeError("commit failed")

    before = await _row(database, signed.user_id)
    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    response = await _call(client, "PATCH", bearer(signed.access_token))

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert NEW_NAME not in response.text  # no profile of an update that was not kept
    assert await _row(database, signed.user_id) == before


# ----------------------------------------------------------------- logs


async def test_the_logs_carry_no_token_header_email_name_id_or_key(
    client: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await execute(database, update(User).values(display_name="Private Name One"))
    claims = _access(auth_settings, signed.access_token)
    capsys.readouterr()

    await client.get(ME, headers=bearer(signed.access_token))
    await client.patch(
        ME, json={"display_name": "Private Name Two"}, headers=bearer(signed.access_token)
    )
    await client.get(ME, headers=bearer("not-a-jwt"))
    await client.get(ME, headers={"Authorization": "Basic dXNlcjpwYXNz"})

    output = capsys.readouterr().out
    for private in (
        signed.access_token,
        signed.refresh_token,
        f"Bearer {signed.access_token}",
        "dXNlcjpwYXNz",
        signed.email,
        signed.email.lower(),
        "Private Name One",
        "Private Name Two",
        str(signed.user_id),
        signed.user_id.hex,
        str(claims.jti),
        claims.jti.hex,
        f"cx:deny:{claims.jti}",
    ):
        assert private not in output
    requests = [line for line in _log_lines(output) if line["event"] == "http_request"]
    assert [line["path"] for line in requests] == [ME] * 4  # the capture saw each request
    expected = IdentifierHasher(auth_settings).user_id(signed.user_id)
    assert [line["user_id_hash"] for line in requests] == [expected, expected, None, None]


# ---------------------------------------------- the challenge helper itself


@pytest.mark.parametrize(
    ("code", "challenged"),
    [
        (ErrorCode.AUTH_TOKEN_INVALID, True),
        (ErrorCode.AUTH_SESSION_EXPIRED, True),
        (ErrorCode.AUTH_INVALID_CREDENTIALS, True),
        (ErrorCode.VALIDATION_FAILED, False),
        (ErrorCode.FORBIDDEN_NOT_PERMITTED, False),
        (ErrorCode.RATE_LIMITED, False),
        (ErrorCode.INTERNAL_ERROR, False),
        (ErrorCode.UPSTREAM_UNAVAILABLE, False),
    ],
)
async def test_the_helper_names_the_scheme_on_a_401_and_on_nothing_else(
    code: ErrorCode, challenged: bool
) -> None:
    """S8-D5: any 401 gets exactly the challenge; any other error passes unchanged."""
    raised = AppError(code)

    with pytest.raises(AppError) as caught:
        async with bearer_challenge():
            raise raised

    assert caught.value.code is code
    assert caught.value.headers == (BEARER_CHALLENGE if challenged else {})
    assert (caught.value is raised) is not challenged  # passed through as it was


async def test_the_helper_lets_any_other_exception_through() -> None:
    with pytest.raises(RuntimeError, match="not an AppError"):
        async with bearer_challenge():
            raise RuntimeError("not an AppError")
