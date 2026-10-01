"""Bearer authentication — ADR 0011 ("Authorization", C8, C10, K2, D5, D8);
Stage 7 decisions S7-D1 to S7-D6, S7-D12, S7-D14.

No production route is protected yet (logout comes next), so probe routes
defined only in this module stand in for one. They run the whole application
on the suite's own PostgreSQL and Redis database 15. Tokens that must be
malformed or forged are built here with the test run's own synthetic secret.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import jwt
import pytest
from fastapi import APIRouter, FastAPI, Request
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import update

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.core.config import Settings
from app.core.denylist import AccessTokenDenylist
from app.core.identifiers import IdentifierHasher
from app.core.tokens import TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from app.schemas.auth import RefreshRequest
from app.services.auth_service import Principal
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

PROBE = "/probe/protected"
REFUSED_DSN = "postgresql+asyncpg://nobody-here@127.0.0.1:9/no_such_database"
CHALLENGE = "Bearer"

_probe = APIRouter()


@_probe.get(PROBE)
async def protected(request: Request, principal: CurrentPrincipal) -> dict[str, bool]:
    request.app.state.last_principal = principal  # test-only: lets a test inspect it
    return {"authenticated": True}


@_probe.post(PROBE)
async def protected_with_body(principal: CurrentPrincipal, body: RefreshRequest) -> dict[str, bool]:
    return {"authenticated": True}


@pytest.fixture
def probed(app: FastAPI) -> FastAPI:
    app.include_router(_probe)
    return app


@pytest.fixture
def probe(probed: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(probed)


@pytest.fixture
async def signed(probe: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(probe, database, "Reader@Example.ORG")


@pytest.fixture
async def unreachable(app_for: AppFactory, client_for: ClientFactory) -> AsyncIterator[AsyncClient]:
    """An app whose Redis and PostgreSQL are both out of reach: any use is a 503."""
    app = app_for(settings_for(REFUSED_DSN, REFUSED_REDIS_URL))
    app.include_router(_probe)
    yield client_for(app)


def _assert_unauthenticated(response: Response, code: str = "AUTH_TOKEN_INVALID") -> None:
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == code
    assert error["details"] == []
    assert response.headers["WWW-Authenticate"] == CHALLENGE  # exactly; no error= (S7-D12)


def _log_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def _access_line(output: str) -> dict[str, Any]:
    return [line for line in _log_lines(output) if line["event"] == "http_request"][-1]


# ------------------------------------------------------------ the header


@pytest.mark.parametrize(
    "header",
    [
        None,
        "Basic dXNlcjpwYXNz",
        "Token abc.def.ghi",
        "Bearer",
        "Bearer ",
        "Bearer  {token}",
        "Bearer {token} extra",
        "Bearer\t{token}",
        "Bearer {long}",
    ],
    ids=[
        "missing",
        "basic-scheme",
        "other-scheme",
        "scheme-only",
        "no-token",
        "two-spaces",
        "space-in-token",
        "tab",
        "over-2048",
    ],
)
async def test_a_malformed_authorization_header_is_refused(
    probe: AsyncClient, signed: SignedIn, header: str | None
) -> None:
    headers = {}
    if header is not None:
        headers["Authorization"] = header.format(token=signed.access_token, long="a" * 2_049)

    response = await probe.get(PROBE, headers=headers)

    _assert_unauthenticated(response)
    assert signed.access_token not in response.text


async def test_a_repeated_authorization_header_is_refused(
    probe: AsyncClient, signed: SignedIn
) -> None:
    value = f"Bearer {signed.access_token}"

    response = await probe.get(PROBE, headers=[("Authorization", value), ("Authorization", value)])

    _assert_unauthenticated(response)


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER", "BeArEr"])
async def test_the_scheme_is_matched_in_any_letter_case(
    probe: AsyncClient, signed: SignedIn, scheme: str
) -> None:
    response = await probe.get(PROBE, headers={"Authorization": f"{scheme} {signed.access_token}"})

    assert response.status_code == 200


# --------------------------------------------------------- the access JWT


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _claims(**changes: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 600,
        "type": "access",
    }
    claims.update(changes)
    return claims


def _signed(settings: Settings, claims: dict[str, Any], *, key: str | None = None) -> str:
    secret = key if key is not None else settings.jwt_secret.get_secret_value()
    return jwt.encode(claims, secret, algorithm="HS256")


_TokenFactory = Callable[[Settings, SignedIn], str]
_TOKENS: dict[str, tuple[_TokenFactory, str]] = {
    "malformed": (lambda _s, _i: "not-a-jwt", "AUTH_TOKEN_INVALID"),
    "bad-signature": (
        lambda s, _i: _signed(s, _claims(), key=secrets.token_urlsafe(48)),
        "AUTH_TOKEN_INVALID",
    ),
    "alg-none": (
        lambda _s, _i: (
            _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
            + "."
            + _b64(json.dumps(_claims()).encode())
            + "."
        ),
        "AUTH_TOKEN_INVALID",
    ),
    "hs512": (
        lambda s, _i: jwt.encode(_claims(), s.jwt_secret.get_secret_value(), algorithm="HS512"),
        "AUTH_TOKEN_INVALID",
    ),
    "refresh-token": (lambda _s, i: i.refresh_token, "AUTH_TOKEN_INVALID"),
    "extra-claim": (lambda s, _i: _signed(s, _claims(email="a@b.co")), "AUTH_TOKEN_INVALID"),
    "missing-claim": (
        lambda s, _i: _signed(s, {k: v for k, v in _claims().items() if k != "jti"}),
        "AUTH_TOKEN_INVALID",
    ),
    "non-uuid-sub": (lambda s, _i: _signed(s, _claims(sub="user-1")), "AUTH_TOKEN_INVALID"),
    "future-iat": (
        lambda s, _i: (
            TokenService(s, clock=lambda: int(time.time()) + 3_600)
            .issue(uuid.uuid4(), TokenType.ACCESS)
            .token
        ),
        "AUTH_TOKEN_INVALID",
    ),
    "expired": (
        lambda s, _i: (
            TokenService(s, clock=lambda: int(time.time()) - 3_600)
            .issue(uuid.uuid4(), TokenType.ACCESS)
            .token
        ),
        "AUTH_SESSION_EXPIRED",
    ),
}


@pytest.mark.parametrize(("make", "code"), _TOKENS.values(), ids=_TOKENS)
async def test_a_token_that_does_not_verify_touches_neither_redis_nor_postgresql(
    unreachable: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    make: _TokenFactory,
    code: str,
) -> None:
    token = make(auth_settings, signed)

    response = await unreachable.get(PROBE, headers=bearer(token))

    _assert_unauthenticated(response, code)  # a 503 would mean an upstream was used
    assert token not in response.text


async def test_a_malformed_header_touches_neither_upstream(unreachable: AsyncClient) -> None:
    _assert_unauthenticated(await unreachable.get(PROBE))


# ------------------------------------------------------ denylist and user


async def test_a_denylisted_token_is_an_expired_session(
    probed: FastAPI, probe: AsyncClient, signed: SignedIn, auth_settings: Settings
) -> None:
    claims = TokenService(auth_settings).verify(signed.access_token, TokenType.ACCESS)
    await AccessTokenDenylist(probed.state.redis).revoke(claims)

    _assert_unauthenticated(
        await probe.get(PROBE, headers=bearer(signed.access_token)), "AUTH_SESSION_EXPIRED"
    )


@pytest.mark.parametrize("status", [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED])
async def test_an_account_that_is_not_active_is_an_expired_session(
    probe: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
    status: UserStatus,
) -> None:
    await execute(database, update(User).values(status=status))
    capsys.readouterr()

    response = await probe.get(PROBE, headers=bearer(signed.access_token))

    _assert_unauthenticated(response, "AUTH_SESSION_EXPIRED")
    expected = IdentifierHasher(auth_settings).user_id(signed.user_id)
    assert _access_line(capsys.readouterr().out)["user_id_hash"] == expected  # S7-D5


async def test_a_null_status_is_a_500_without_a_challenge(
    probe: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await execute(database, update(User).values(status=None))
    capsys.readouterr()

    response = await probe.get(PROBE, headers=bearer(signed.access_token))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "WWW-Authenticate" not in response.headers
    lines = _log_lines(capsys.readouterr().out)
    (fault,) = [line for line in lines if line["event"] == "auth_integrity_fault"]
    assert fault["user_id_hash"] == IdentifierHasher(auth_settings).user_id(signed.user_id)


async def test_a_token_whose_user_is_gone_is_an_expired_session(
    probe: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S7-D6: a valid signature, but no such user."""
    orphan = TokenService(auth_settings).issue(uuid.uuid4(), TokenType.ACCESS).token
    capsys.readouterr()

    response = await probe.get(PROBE, headers=bearer(orphan))

    _assert_unauthenticated(response, "AUTH_SESSION_EXPIRED")
    assert _access_line(capsys.readouterr().out)["user_id_hash"] is None


# ------------------------------------------------------------- success


async def test_a_valid_token_yields_its_principal(
    probed: FastAPI,
    probe: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    claims = TokenService(auth_settings).verify(signed.access_token, TokenType.ACCESS)
    capsys.readouterr()

    response = await probe.get(PROBE, headers=bearer(signed.access_token))

    assert (response.status_code, response.json()) == (200, {"authenticated": True})
    assert "WWW-Authenticate" not in response.headers
    principal: Principal = probed.state.last_principal
    assert (principal.user_id, principal.access_jti, principal.access_exp) == (
        signed.user_id,
        claims.jti,
        claims.exp,
    )
    assert principal.claims == claims
    assert str(signed.user_id) not in repr(principal)
    attribute = "claims"
    with pytest.raises(AttributeError):  # frozen: a principal cannot be altered
        setattr(principal, attribute, claims)
    expected = IdentifierHasher(auth_settings).user_id(signed.user_id)
    assert _access_line(capsys.readouterr().out)["user_id_hash"] == expected


async def test_a_bad_bearer_with_a_bad_body_is_a_401(probe: AsyncClient) -> None:
    """S7-D4: authentication runs before the body is validated."""
    response = await probe.post(
        PROBE, json={"unexpected": 1}, headers={"Authorization": "Bearer x"}
    )

    _assert_unauthenticated(response)


# ------------------------------------------------------------- failures


async def test_redis_out_of_reach_is_a_503_before_the_database(
    app_for: AppFactory,
    client_for: ClientFactory,
    signed: SignedIn,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked_up: list[object] = []

    async def spy(*args: object) -> None:
        looked_up.append(args)

    monkeypatch.setattr(AuthRepository, "find_user_by_id", spy)
    app = app_for(settings_for(database, REFUSED_REDIS_URL))
    app.include_router(_probe)

    response = await client_for(app).get(PROBE, headers=bearer(signed.access_token))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert "WWW-Authenticate" not in response.headers
    assert looked_up == []  # the denylist is checked before the database is read


async def test_with_both_upstreams_down_redis_fails_first(
    unreachable: AsyncClient, signed: SignedIn, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()

    response = await unreachable.get(PROBE, headers=bearer(signed.access_token))

    assert response.status_code == 503
    events = [line["event"] for line in _log_lines(capsys.readouterr().out)]
    assert "redis_unavailable" in events
    assert "database_unavailable" not in events


# ----------------------------------------------------------------- logs


async def test_the_logs_carry_no_token_jti_user_id_email_or_header(
    probe: AsyncClient,
    signed: SignedIn,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    claims = TokenService(auth_settings).verify(signed.access_token, TokenType.ACCESS)
    capsys.readouterr()

    await probe.get(PROBE, headers=bearer(signed.access_token))
    await probe.get(PROBE, headers=bearer("not-a-jwt"))
    await probe.get(PROBE, headers={"Authorization": "Basic dXNlcjpwYXNz"})

    output = capsys.readouterr().out
    for private in (
        signed.access_token,
        signed.refresh_token,
        f"Bearer {signed.access_token}",
        "dXNlcjpwYXNz",
        str(claims.jti),
        claims.jti.hex,
        str(signed.user_id),
        signed.user_id.hex,
        signed.email,
        signed.email.lower(),
        f"cx:deny:{claims.jti}",
    ):
        assert private not in output
