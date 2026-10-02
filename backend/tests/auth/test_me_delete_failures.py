"""``DELETE /api/v1/auth/me`` — bearer refusals, ordering, upstream failures,
atomicity and logs. ADR 0011 (C7, C8, K2, B12, D5, D8, D12); Stage 7 decisions
S7-D3, S7-D4, S7-D12; Stage 8 S8-D5 to S8-D7, S8-D18.

Every bearer 401 carries exactly ``WWW-Authenticate: Bearer`` and comes before
the limit and any password work; no 500 or 503 names a scheme. Whatever fails
before the commit leaves the account, its tokens and the denylist as they were,
except the one accepted residual: a commit that fails after the denylist write.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import jwt
import pytest
from fastapi import FastAPI, Request
from httpx import AsyncClient, Response
from pydantic import SecretStr
from redis import Redis as SyncRedis
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    CountingHasher,
    bearer,
    execute,
    password,
    seed_account,
)
from tests.database.conftest import settings_for

ME = "/api/v1/auth/me"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"
LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")


@dataclass(frozen=True)
class Member:
    """An active account, signed in through the real login endpoint."""

    user_id: uuid.UUID
    email: str
    secret: str = field(repr=False)
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


@pytest.fixture
async def member(client: AsyncClient, database: SecretStr) -> Member:
    email, secret = "Reader@Example.ORG", password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": secret})
    data = response.json()["data"]
    return Member(user_id, email, secret, data["access_token"], data["refresh_token"])


async def _delete(client: AsyncClient, headers: Any, secret: str) -> Response:
    return await client.request("DELETE", ME, json={"password": secret}, headers=headers)


async def _state(database: SecretStr, user_id: uuid.UUID) -> tuple[Any, ...]:
    """The account's row and its refresh tokens, as stored."""
    (row,) = await execute(database, select(User.__table__).where(User.id == user_id))
    tokens = await execute(
        database,
        select(RefreshToken.__table__)
        .where(RefreshToken.user_id == user_id)
        .order_by(RefreshToken.jti),
    )
    return row, tokens


def _claims(settings: Settings, access_token: str) -> TokenClaims:
    return TokenService(settings).verify(access_token, TokenType.ACCESS)


def _denied(owned_redis: SecretStr, claims: TokenClaims) -> bool:
    with SyncRedis.from_url(owned_redis.get_secret_value(), socket_timeout=2) as redis:
        return bool(redis.exists(f"cx:deny:{claims.jti}"))


def _assert_challenged(response: Response, code: str) -> None:
    assert response.status_code == 401
    error = response.json()["error"]
    assert (error["code"], error["details"]) == (code, [])
    assert response.headers["WWW-Authenticate"] == "Bearer"  # exactly (S7-D12, S8-D5)
    assert not any(name in response.headers for name in LIMIT_HEADERS)  # before the limit


def _assert_unchallenged(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "WWW-Authenticate" not in response.headers


# ------------------------------------------------------- bearer refusals


def _forged(member: Member) -> str:
    now = int(time.time())
    claims = {"sub": str(member.user_id), "jti": str(uuid.uuid4()), "type": "access"}
    return jwt.encode({**claims, "iat": now, "exp": now + 600}, secrets.token_urlsafe(48))


def _expired(settings: Settings, member: Member) -> str:
    issuer = TokenService(settings, clock=lambda: int(time.time()) - 3_600)
    return issuer.issue(member.user_id, TokenType.ACCESS).token


_UNVERIFIED: dict[str, tuple[Any, str]] = {
    "bad-signature": (lambda _s, m: bearer(_forged(m)), "AUTH_TOKEN_INVALID"),
    "expired": (lambda s, m: bearer(_expired(s, m)), "AUTH_SESSION_EXPIRED"),
    "refresh-as-access": (lambda _s, m: bearer(m.refresh_token), "AUTH_TOKEN_INVALID"),
    "malformed": (lambda _s, _m: {"Authorization": "Bearer"}, "AUTH_TOKEN_INVALID"),
    "wrong-scheme": (
        lambda _s, m: {"Authorization": f"Basic {m.access_token}"},
        "AUTH_TOKEN_INVALID",
    ),
    "duplicate": (
        lambda _s, m: [("Authorization", f"Bearer {m.access_token}")] * 2,
        "AUTH_TOKEN_INVALID",
    ),
    "missing": (lambda _s, _m: {}, "AUTH_TOKEN_INVALID"),
}


@pytest.mark.parametrize(("headers", "code"), _UNVERIFIED.values(), ids=_UNVERIFIED)
async def test_a_bearer_refusal_comes_before_the_limit_and_any_password_work(
    client: AsyncClient,
    member: Member,
    hasher: CountingHasher,
    auth_settings: Settings,
    database: SecretStr,
    headers: Any,
    code: str,
) -> None:
    before, verifications = await _state(database, member.user_id), hasher.verify_calls

    response = await _delete(client, headers(auth_settings, member), member.secret)

    _assert_challenged(response, code)
    assert hasher.verify_calls == verifications
    assert await _state(database, member.user_id) == before


@pytest.fixture
def unreachable(app_for: AppFactory, client_for: ClientFactory) -> AsyncClient:
    """An app whose Redis and PostgreSQL are both out of reach: any use is a 503."""
    return client_for(app_for(settings_for(REFUSED_DSN, REFUSED_REDIS_URL)))


@pytest.mark.parametrize(("headers", "code"), _UNVERIFIED.values(), ids=_UNVERIFIED)
async def test_a_token_that_does_not_verify_touches_neither_redis_nor_postgresql(
    unreachable: AsyncClient,
    member: Member,
    auth_settings: Settings,
    headers: Any,
    code: str,
) -> None:
    response = await _delete(unreachable, headers(auth_settings, member), member.secret)

    _assert_challenged(response, code)  # a 503 would mean an upstream was used


async def test_a_denylisted_token_is_a_401(
    app: FastAPI,
    client: AsyncClient,
    member: Member,
    hasher: CountingHasher,
    auth_settings: Settings,
    database: SecretStr,
) -> None:
    await AccessTokenDenylist(app.state.redis).revoke(_claims(auth_settings, member.access_token))
    before, verifications = await _state(database, member.user_id), hasher.verify_calls

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_challenged(response, "AUTH_SESSION_EXPIRED")
    assert hasher.verify_calls == verifications
    assert await _state(database, member.user_id) == before


async def test_a_token_whose_account_is_gone_is_a_401(
    client: AsyncClient, auth_settings: Settings
) -> None:
    orphan = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token

    _assert_challenged(await _delete(client, bearer(orphan), password()), "AUTH_SESSION_EXPIRED")


@pytest.mark.parametrize("status", [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED])
async def test_an_account_that_is_not_active_is_refused_before_any_password_work(
    client: AsyncClient,
    member: Member,
    hasher: CountingHasher,
    database: SecretStr,
    status: UserStatus,
) -> None:
    earlier = datetime(2026, 9, 1, tzinfo=UTC)
    await execute(
        database,
        update(User).values(status=status, deletion_requested_at=earlier, purge_after=earlier),
    )
    before, verifications = await _state(database, member.user_id), hasher.verify_calls

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_challenged(response, "AUTH_SESSION_EXPIRED")
    assert hasher.verify_calls == verifications
    assert await _state(database, member.user_id) == before  # an earlier request's times stay


async def test_a_null_status_is_a_500_without_a_challenge(
    client: AsyncClient, member: Member, hasher: CountingHasher, database: SecretStr
) -> None:
    """D8: an integrity fault, never read as active."""
    await execute(database, update(User).values(status=None))
    before, verifications = await _state(database, member.user_id), hasher.verify_calls

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert hasher.verify_calls == verifications
    assert await _state(database, member.user_id) == before


# ------------------------------------------------------------- upstreams


async def test_redis_out_of_reach_is_a_503_before_the_database(
    app_for: AppFactory,
    client_for: ClientFactory,
    member: Member,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reached: list[str] = []

    async def spy(*_args: object) -> None:
        reached.append("database")

    for name in ("find_user_by_id", "request_deletion", "revoke_refresh_tokens_of"):
        monkeypatch.setattr(AuthRepository, name, spy)
    before = await _state(database, member.user_id)
    caller = client_for(app_for(settings_for(database, REFUSED_REDIS_URL)))

    response = await _delete(caller, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    assert reached == []  # the denylist is checked first, and failed closed
    assert await _state(database, member.user_id) == before


async def _refused(_client: Redis) -> None:
    raise RedisError("refused")


async def test_redis_failing_at_the_limit_is_a_503_before_any_password_work(
    client: AsyncClient,
    member: Member,
    hasher: CountingHasher,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_check(self: RateLimiter, _request: Request, _email: str) -> None:
        await self._redis.run(_refused)  # through the real fail-closed path (B12)

    monkeypatch.setattr(RateLimiter, "check_login", failing_check)
    before, verifications = await _state(database, member.user_id), hasher.verify_calls

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    assert not any(name in response.headers for name in LIMIT_HEADERS)  # no decision made
    assert hasher.verify_calls == verifications
    assert await _state(database, member.user_id) == before


async def test_redis_failing_at_the_denylist_write_is_a_503_and_rolls_back(
    client: AsyncClient,
    member: Member,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S8-D7: the write comes before the commit, so its failure undoes the rest."""

    async def failing_write(self: AccessTokenDenylist, _claims: TokenClaims) -> None:
        await self._redis.run(_refused)

    monkeypatch.setattr(AccessTokenDenylist, "revoke", failing_write)
    before = await _state(database, member.user_id)

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    assert all(name in response.headers for name in LIMIT_HEADERS)  # the limit had run (S8-D18)
    row, tokens = await _state(database, member.user_id)
    assert (row, tokens) == before
    assert row["status"] is UserStatus.ACTIVE
    assert all(token["revoked_at"] is None for token in tokens)
    assert not _denied(owned_redis, _claims(auth_settings, member.access_token))


async def test_a_failure_after_the_account_is_marked_keeps_nothing(
    client: AsyncClient,
    member: Member,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_revocation(*_args: object) -> int:
        raise RuntimeError("revocation failed")

    monkeypatch.setattr(AuthRepository, "revoke_refresh_tokens_of", failing_revocation)
    before = await _state(database, member.user_id)

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert await _state(database, member.user_id) == before  # the account update rolled back
    assert not _denied(owned_redis, _claims(auth_settings, member.access_token))


async def test_a_failed_commit_is_a_500_with_the_accepted_residual(
    client: AsyncClient,
    member: Member,
    auth_settings: Settings,
    database: SecretStr,
    owned_redis: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S8-D7: the denylist was written before the commit failed, so the token in
    use stays denied while the account and its other sessions are left as they were."""

    async def failing_commit(_: AsyncSession) -> None:
        raise RuntimeError("commit failed")

    before = await _state(database, member.user_id)
    monkeypatch.setattr(AsyncSession, "commit", failing_commit)

    response = await _delete(client, bearer(member.access_token), member.secret)

    _assert_unchallenged(response, 500, "INTERNAL_ERROR")
    assert "deletion_requested" not in response.text  # no receipt for what was not kept
    assert await _state(database, member.user_id) == before
    assert _denied(owned_redis, _claims(auth_settings, member.access_token))


async def test_postgresql_out_of_reach_is_a_503_without_detail(
    app_for: AppFactory,
    client_for: ClientFactory,
    auth_settings: Settings,
    owned_redis: SecretStr,
) -> None:
    caller = client_for(app_for(settings_for(REFUSED_DSN, owned_redis)))
    token = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token

    response = await _delete(caller, bearer(token), password())

    _assert_unchallenged(response, 503, "UPSTREAM_UNAVAILABLE")
    for detail in ("postgres", "127.0.0.1", "nobody-here", "no_such_database"):
        assert detail not in response.text


# ----------------------------------------------------------------- logs


async def test_the_logs_carry_no_password_token_header_email_name_id_or_key(
    client: AsyncClient,
    member: Member,
    auth_settings: Settings,
    database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await execute(database, update(User).values(display_name="Private Name"))
    claims = _claims(auth_settings, member.access_token)
    wrong = password(18)
    capsys.readouterr()

    await _delete(client, bearer(member.access_token), wrong)
    await _delete(client, bearer("not-a-jwt"), member.secret)
    await _delete(client, {"Authorization": "Basic dXNlcjpwYXNz"}, member.secret)
    await _delete(client, bearer(member.access_token), member.secret)

    output = capsys.readouterr().out
    for private in (
        wrong,
        member.secret,
        member.access_token,
        member.refresh_token,
        f"Bearer {member.access_token}",
        "dXNlcjpwYXNz",
        member.email,
        member.email.lower(),
        "Private Name",
        str(member.user_id),
        member.user_id.hex,
        str(claims.jti),
        claims.jti.hex,
        f"cx:deny:{claims.jti}",
    ):
        assert private not in output
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    access = [line for line in lines if line["event"] == "http_request"]
    expected = IdentifierHasher(auth_settings).user_id(member.user_id)
    assert [(line["status_code"], line["error_code"], line["user_id_hash"]) for line in access] == [
        (401, "AUTH_INVALID_CREDENTIALS", expected),
        (401, "AUTH_TOKEN_INVALID", None),
        (401, "AUTH_TOKEN_INVALID", None),
        (202, None, expected),
    ]
