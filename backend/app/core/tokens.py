"""Access and refresh tokens — REQ-SEC-003, REQ-SEC-007; ADR 0011, Stage 3 S3-D3.

HS256 JWTs signed with ``JWT_SECRET``. A token carries exactly ``sub`` (the
user's UUID), ``jti`` (a random UUID), ``iat`` and ``exp`` (whole seconds) and
``type`` (``access`` or ``refresh``): no email, role or any other claim.

Verification, in order: at most ``MAX_TOKEN_LENGTH`` characters; signature,
algorithm (HS256 only, so ``none`` and algorithm confusion are refused), expiry
and required claims by PyJWT with zero leeway; then this module's own checks,
because PyJWT alone accepts extra claims and float, boolean or string times:
exactly the five claims, the expected type, canonical UUIDs, integer times,
``iat`` not in the future, and a lifetime within the configured one for that
type. An expired token is ``AUTH_SESSION_EXPIRED``; every other failure is
``AUTH_TOKEN_INVALID``. Neither error carries the token, the key or PyJWT's
own message.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import jwt

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

ALGORITHM = "HS256"
MAX_TOKEN_LENGTH = 2_048
CLAIMS = frozenset({"sub", "jti", "iat", "exp", "type"})


class TokenType(StrEnum):
    ACCESS = "access"
    REFRESH = "refresh"


@dataclass(frozen=True, slots=True)
class TokenClaims:
    sub: uuid.UUID
    jti: uuid.UUID
    iat: int
    exp: int
    type: TokenType


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str = field(repr=False)  # a credential: never in a repr
    claims: TokenClaims


def _now() -> int:
    return int(time.time())


def _invalid() -> AppError:
    return AppError(ErrorCode.AUTH_TOKEN_INVALID)


def _uuid(value: Any) -> uuid.UUID:
    """A canonical, lower-case, hyphenated UUID string, or AUTH_TOKEN_INVALID."""
    if not isinstance(value, str):
        raise _invalid()
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise _invalid() from None
    if str(parsed) != value:
        raise _invalid()
    return parsed


def _seconds(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid()
    return value


class TokenService:
    """Issues and verifies the application's JWTs."""

    def __init__(self, settings: Settings, clock: Callable[[], int] = _now) -> None:
        self._key = settings.jwt_secret
        self._lifetimes = {
            TokenType.ACCESS: settings.jwt_access_ttl_seconds,
            TokenType.REFRESH: settings.jwt_refresh_ttl_seconds,
        }
        self._clock = clock

    def issue(
        self, user_id: uuid.UUID, token_type: TokenType, *, expires_at: int | None = None
    ) -> IssuedToken:
        """A new token for ``user_id``, living for the configured lifetime of its type.

        ``expires_at`` lets a rotated refresh token inherit its family's expiry
        (ADR 0011, D4). It must lie after now and within the refresh lifetime.
        """
        iat = self._clock()
        latest = iat + self._lifetimes[token_type]
        if expires_at is None:
            exp = latest
        elif token_type is TokenType.REFRESH and iat < expires_at <= latest:
            exp = expires_at
        else:
            raise ValueError("an inherited expiry must be a refresh expiry within its lifetime")
        claims = TokenClaims(sub=user_id, jti=uuid.uuid4(), iat=iat, exp=exp, type=token_type)
        payload = {
            "sub": str(claims.sub),
            "jti": str(claims.jti),
            "iat": iat,
            "exp": exp,
            "type": token_type.value,
        }
        token = jwt.encode(payload, self._key.get_secret_value(), algorithm=ALGORITHM)
        return IssuedToken(token=token, claims=claims)

    def verify(self, token: str, expected: TokenType) -> TokenClaims:
        """The claims of a valid token of type ``expected``; otherwise an AppError."""
        if len(token) > MAX_TOKEN_LENGTH:
            raise _invalid()
        try:
            payload = jwt.decode(
                token,
                self._key.get_secret_value(),
                algorithms=[ALGORITHM],
                options={"require": sorted(CLAIMS)},
                leeway=0,
            )
        except jwt.ExpiredSignatureError:
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED) from None
        except jwt.InvalidTokenError:
            raise _invalid() from None
        return self._checked(payload, expected)

    def _checked(self, payload: dict[str, Any], expected: TokenType) -> TokenClaims:
        if set(payload) != CLAIMS or payload["type"] != expected.value:
            raise _invalid()
        iat, exp = _seconds(payload["iat"]), _seconds(payload["exp"])
        if iat > self._clock() or not 0 < exp - iat <= self._lifetimes[expected]:
            raise _invalid()
        return TokenClaims(
            sub=_uuid(payload["sub"]),
            jti=_uuid(payload["jti"]),
            iat=iat,
            exp=exp,
            type=expected,
        )
