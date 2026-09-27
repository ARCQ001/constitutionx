"""Access and refresh tokens — REQ-SEC-003, REQ-SEC-007; ADR 0011, Stage 3 S3-D3.

Every key here is synthetic (the test settings' own, or made up per test).
Forged tokens are built with PyJWT or by hand to exercise each attack.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from collections.abc import Callable
from typing import Any

import jwt
import pytest

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.tokens import (
    CLAIMS,
    MAX_TOKEN_LENGTH,
    IssuedToken,
    TokenService,
    TokenType,
    _uuid,
)

_DROP = object()


def _key(settings: Settings) -> str:
    return settings.jwt_secret.get_secret_value()


def _payload(**changes: Any) -> dict[str, Any]:
    """A well-formed access payload, with ``changes`` applied (``_DROP`` removes a claim)."""
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 600,
        "type": "access",
    }
    payload.update(changes)
    return {name: value for name, value in payload.items() if value is not _DROP}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _json(obj: dict[str, Any]) -> str:
    return _b64(json.dumps(obj).encode())


def _hand_signed(settings: Settings, header: dict[str, Any], payload: dict[str, Any]) -> str:
    """HMAC-SHA-256 over any header: e.g. one that claims another algorithm."""
    signing_input = f"{_json(header)}.{_json(payload)}"
    digest = hmac.new(_key(settings).encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(digest)}"


def _forged(settings: Settings, payload: dict[str, Any], *, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, _key(settings), algorithm=algorithm)


def _valid(settings: Settings, token_type: TokenType = TokenType.ACCESS) -> str:
    return TokenService(settings).issue(uuid.uuid4(), token_type).token


def _with_payload(token: str, payload: dict[str, Any]) -> str:
    header, _, signature = token.split(".")
    return f"{header}.{_json(payload)}.{signature}"


def _with_signature_flipped(token: str) -> str:
    header, payload, signature = token.split(".")
    flipped = signature[:-1] + ("A" if signature[-1] != "A" else "B")
    return f"{header}.{payload}.{flipped}"


# ------------------------------------------------------------------ issuing


def test_a_token_round_trips(settings: Settings) -> None:
    service = TokenService(settings)
    user_id = uuid.uuid4()

    issued = service.issue(user_id, TokenType.ACCESS)

    assert service.verify(issued.token, TokenType.ACCESS) == issued.claims
    assert issued.claims.sub == user_id


def test_a_token_carries_exactly_the_five_claims_and_hs256(settings: Settings) -> None:
    """REQ-SEC-007: sub, jti, iat, exp, type; no email, role or any other claim."""
    token = _valid(settings)

    payload = jwt.decode(token, options={"verify_signature": False})
    assert set(payload) == CLAIMS == {"sub", "jti", "iat", "exp", "type"}
    assert jwt.get_unverified_header(token) == {"alg": "HS256", "typ": "JWT"}
    assert str(uuid.UUID(payload["sub"])) == payload["sub"]
    assert isinstance(payload["iat"], int)
    assert isinstance(payload["exp"], int)
    assert payload["type"] == "access"


@pytest.mark.parametrize(
    ("token_type", "lifetime"), [(TokenType.ACCESS, 900), (TokenType.REFRESH, 2_592_000)]
)
def test_a_token_lives_for_its_configured_lifetime(
    settings: Settings, token_type: TokenType, lifetime: int
) -> None:
    claims = TokenService(settings, clock=lambda: 1_900_000_000).issue(uuid.uuid4(), token_type)

    assert (claims.claims.iat, claims.claims.exp) == (1_900_000_000, 1_900_000_000 + lifetime)
    assert claims.claims.type is token_type


def test_every_token_has_its_own_jti(settings: Settings) -> None:
    service = TokenService(settings)

    jtis = {service.issue(uuid.uuid4(), TokenType.ACCESS).claims.jti for _ in range(20)}

    assert len(jtis) == 20


def test_a_refresh_token_can_inherit_its_familys_expiry(settings: Settings) -> None:
    """ADR 0011, D4: a rotated refresh token keeps the family's absolute expiry."""
    now = int(time.time())
    service = TokenService(settings, clock=lambda: now)

    issued = service.issue(uuid.uuid4(), TokenType.REFRESH, expires_at=now + 3_600)

    assert issued.claims.exp == now + 3_600
    assert service.verify(issued.token, TokenType.REFRESH) == issued.claims


@pytest.mark.parametrize(
    ("token_type", "offset"),
    [
        (TokenType.REFRESH, 2_592_001),  # beyond the refresh lifetime
        (TokenType.REFRESH, 0),  # not after now
        (TokenType.REFRESH, -60),  # already past
        (TokenType.ACCESS, 60),  # access tokens never inherit
    ],
)
def test_an_inherited_expiry_outside_its_bounds_is_refused(
    settings: Settings, token_type: TokenType, offset: int
) -> None:
    now = int(time.time())

    with pytest.raises(ValueError, match="inherited expiry"):
        TokenService(settings, clock=lambda: now).issue(
            uuid.uuid4(), token_type, expires_at=now + offset
        )


def test_an_issued_token_is_never_in_a_repr(settings: Settings) -> None:
    issued = TokenService(settings).issue(uuid.uuid4(), TokenType.ACCESS)

    assert issued.token not in repr(issued)
    assert isinstance(issued, IssuedToken)


def test_the_key_never_reaches_the_token(settings: Settings) -> None:
    assert _key(settings) not in _valid(settings)


# ------------------------------------------------------------------ expiry


@pytest.mark.parametrize("token_type", [TokenType.ACCESS, TokenType.REFRESH])
def test_an_expired_token_is_a_session_expired(settings: Settings, token_type: TokenType) -> None:
    long_ago = int(time.time()) - 3_000_000
    token = TokenService(settings, clock=lambda: long_ago).issue(uuid.uuid4(), token_type).token

    with pytest.raises(AppError) as excinfo:
        TokenService(settings).verify(token, token_type)

    assert excinfo.value.code is ErrorCode.AUTH_SESSION_EXPIRED
    assert excinfo.value.__cause__ is None


# ------------------------------------------------------------ attack matrix

_ATTACKS: dict[str, Callable[[Settings], str]] = {
    "alg-none": lambda _s: f"{_json({'alg': 'none', 'typ': 'JWT'})}.{_json(_payload())}.",
    "hs512-same-key": lambda s: _forged(s, _payload(), algorithm="HS512"),
    "rs256-header": lambda s: _hand_signed(s, {"alg": "RS256", "typ": "JWT"}, _payload()),
    "tampered-payload": lambda s: _with_payload(_valid(s), _payload()),
    "tampered-signature": lambda s: _with_signature_flipped(_valid(s)),
    "wrong-secret": lambda _s: jwt.encode(_payload(), secrets.token_urlsafe(48), algorithm="HS256"),
    "refresh-as-access": lambda s: _valid(s, TokenType.REFRESH),
    "unknown-type": lambda s: _forged(s, _payload(type="admin")),
    "missing-sub": lambda s: _forged(s, _payload(sub=_DROP)),
    "missing-jti": lambda s: _forged(s, _payload(jti=_DROP)),
    "missing-iat": lambda s: _forged(s, _payload(iat=_DROP)),
    "missing-exp": lambda s: _forged(s, _payload(exp=_DROP)),
    "missing-type": lambda s: _forged(s, _payload(type=_DROP)),
    "extra-email-claim": lambda s: _forged(s, _payload(email="student@example.test")),
    "extra-role-claim": lambda s: _forged(s, _payload(role="admin")),
    "sub-not-a-uuid": lambda s: _forged(s, _payload(sub="not-a-uuid")),
    "sub-upper-case": lambda s: _forged(s, _payload(sub=str(uuid.uuid4()).upper())),
    "sub-braced": lambda s: _forged(s, _payload(sub="{" + str(uuid.uuid4()) + "}")),
    "sub-integer": lambda s: _forged(s, _payload(sub=42)),
    "jti-not-a-uuid": lambda s: _forged(s, _payload(jti="token-1")),
    "iat-float": lambda s: _forged(s, _payload(iat=time.time() - 1)),
    "iat-boolean": lambda s: _forged(s, _payload(iat=True)),
    "iat-string": lambda s: _forged(s, _payload(iat=str(int(time.time())))),
    "exp-float": lambda s: _forged(s, _payload(exp=time.time() + 600.5)),
    "future-iat": lambda s: _forged(
        s, _payload(iat=int(time.time()) + 120, exp=int(time.time()) + 600)
    ),
    "beyond-access-lifetime": lambda s: _forged(
        s, _payload(iat=int(time.time()), exp=int(time.time()) + 901)
    ),
    "too-long": lambda s: _valid(s) + "A" * MAX_TOKEN_LENGTH,
    "empty": lambda _s: "",
    "one-segment": lambda _s: "abc",
    "two-segments": lambda _s: "abc.def",
    "four-segments": lambda s: _valid(s) + ".extra",
    "bad-base64": lambda _s: "!!!.@@@.###",
    "payload-not-json": lambda _s: (
        f"{_json({'alg': 'HS256', 'typ': 'JWT'})}.{_b64(b'not json')}.c2ln"
    ),
}


@pytest.mark.parametrize("attack", list(_ATTACKS))
def test_an_attack_is_an_invalid_token(settings: Settings, attack: str) -> None:
    token = _ATTACKS[attack](settings)

    with pytest.raises(AppError) as excinfo:
        TokenService(settings).verify(token, TokenType.ACCESS)

    assert excinfo.value.code is ErrorCode.AUTH_TOKEN_INVALID
    assert excinfo.value.__cause__ is None
    assert str(excinfo.value) == "AUTH_TOKEN_INVALID"  # no token, key or PyJWT message


def test_an_access_token_is_not_a_refresh_token(settings: Settings) -> None:
    with pytest.raises(AppError) as excinfo:
        TokenService(settings).verify(_valid(settings, TokenType.ACCESS), TokenType.REFRESH)

    assert excinfo.value.code is ErrorCode.AUTH_TOKEN_INVALID


def test_a_refresh_token_beyond_its_lifetime_is_invalid(settings: Settings) -> None:
    now = int(time.time())
    token = _forged(settings, _payload(type="refresh", iat=now, exp=now + 2_592_001))

    with pytest.raises(AppError) as excinfo:
        TokenService(settings).verify(token, TokenType.REFRESH)

    assert excinfo.value.code is ErrorCode.AUTH_TOKEN_INVALID


def test_a_token_at_the_length_limit_is_still_checked(settings: Settings) -> None:
    """Exactly MAX_TOKEN_LENGTH characters passes the length gate and fails on its merits."""
    token = "a" * MAX_TOKEN_LENGTH

    with pytest.raises(AppError) as excinfo:
        TokenService(settings).verify(token, TokenType.ACCESS)

    assert excinfo.value.code is ErrorCode.AUTH_TOKEN_INVALID


def test_a_non_string_uuid_claim_is_invalid() -> None:
    """PyJWT already refuses a non-string sub or jti; the check stands on its own too."""
    with pytest.raises(AppError) as excinfo:
        _uuid(42)

    assert excinfo.value.code is ErrorCode.AUTH_TOKEN_INVALID
