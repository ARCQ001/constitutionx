"""Authentication dependencies — ADR 0011 ("Authorization", C8, C10, K2, D5);
Stage 7 decisions S7-D1 to S7-D6, S7-D12, S7-D14.

``get_auth_service`` builds the per-request ``AuthService`` over the request's
database session. ``CurrentPrincipal`` is the bearer authentication of a
protected route: it reads the one ``Authorization: Bearer <token>`` header
(S7-D3) and asks the service to authenticate the token. Parsing and token
verification touch neither Redis nor PostgreSQL; the denylist is checked
before the database is read.

Every 401 it produces carries exactly ``WWW-Authenticate: Bearer`` (C8,
S7-D12); a 500 or 503 does not. Because a dependency runs before the body is
validated, a request with a bad bearer and a bad body is a 401 (S7-D4).
``bearer_challenge`` gives a 401 that a protected route's own work raises the
same challenge (S8-D5).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.denylist import AccessTokenDenylist
from app.core.deps import (
    get_db_session,
    get_denylist,
    get_identifier_hasher,
    get_password_hasher,
    get_token_service,
)
from app.core.errors import CATALOG, AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.tokens import MAX_TOKEN_LENGTH, TokenService
from app.services.auth_service import AuthService, Principal

#: The challenge every bearer 401 carries (C8), with no ``error=`` parameter.
BEARER_CHALLENGE = {"WWW-Authenticate": "Bearer"}

_CHALLENGED = frozenset({ErrorCode.AUTH_TOKEN_INVALID, ErrorCode.AUTH_SESSION_EXPIRED})


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    passwords: Annotated[PasswordHasher, Depends(get_password_hasher)],
    tokens: Annotated[TokenService, Depends(get_token_service)],
    identifiers: Annotated[IdentifierHasher, Depends(get_identifier_hasher)],
    denylist: Annotated[AccessTokenDenylist, Depends(get_denylist)],
) -> AuthService:
    """One service per request, over the request's database session."""
    return AuthService(session, passwords, tokens, identifiers, denylist)


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[AuthService, Depends(get_auth_service)]


def _unauthenticated(code: ErrorCode = ErrorCode.AUTH_TOKEN_INVALID) -> AppError:
    return AppError(code, headers=BEARER_CHALLENGE)


def bearer_token(request: Request) -> str:
    """The token of the request's single ``Authorization: Bearer <token>`` header.

    S7-D3: exactly one header; the scheme ``Bearer`` in any letter case; one
    space; a token of 1–2,048 characters with no whitespace in it. Anything
    else is ``AUTH_TOKEN_INVALID``. The header's value is never repeated.
    """
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        raise _unauthenticated()
    scheme, separator, token = values[0].partition(" ")
    if not (scheme.isascii() and scheme.lower() == "bearer" and separator):
        raise _unauthenticated()
    if not 1 <= len(token) <= MAX_TOKEN_LENGTH or any(char.isspace() for char in token):
        raise _unauthenticated()
    return token


async def current_principal(
    token: Annotated[str, Depends(bearer_token)], service: Service
) -> Principal:
    """The authenticated ``Principal``; a 401 always names the Bearer scheme."""
    try:
        return await service.authenticate(token)
    except AppError as error:
        if error.code in _CHALLENGED:
            raise _unauthenticated(error.code) from None
        raise


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


@asynccontextmanager
async def bearer_challenge() -> AsyncIterator[None]:
    """Any 401 raised inside names the Bearer scheme, exactly (C8, S8-D5).

    For a protected route's own work, after ``CurrentPrincipal``: an account
    that stops being active meanwhile is a 401 like any other session end.
    Other errors pass through unchanged, so a 400, 500 or 503 has no challenge.
    """
    try:
        yield
    except AppError as error:
        if CATALOG[error.code].status == 401:
            raise _unauthenticated(error.code) from None
        raise
