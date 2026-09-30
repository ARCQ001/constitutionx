"""Authentication endpoints — §9.7 (REQ-API-012); ADR 0011 (K1, K2, C6);
Stage 5 decision S5-D1; Stage 6 decision S6-D9.

Thin, per §7.2: FastAPI validates the body first, so a malformed request is a
400 that never reaches the rate limiter; the route then applies the §9.6 limit,
which records its decision for the ``X-RateLimit-*`` headers, and delegates.
Refresh is limited per user, so its token is verified first and the limit
applies before the database. Every error is an ``AppError`` rendered by the
shared handlers.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    get_db_session,
    get_identifier_hasher,
    get_password_hasher,
    get_rate_limiter,
    get_token_service,
)
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.core.tokens import TokenService
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserProfile,
)
from app.schemas.envelope import Envelope, ErrorEnvelope
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    passwords: Annotated[PasswordHasher, Depends(get_password_hasher)],
    tokens: Annotated[TokenService, Depends(get_token_service)],
    identifiers: Annotated[IdentifierHasher, Depends(get_identifier_hasher)],
) -> AuthService:
    """One service per request, over the request's database session."""
    return AuthService(session, passwords, tokens, identifiers)


# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
Service = Annotated[AuthService, Depends(get_auth_service)]


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorEnvelope} for status in statuses}


@router.post(
    "/register",
    status_code=201,
    response_model=Envelope[UserProfile],
    responses=_errors(400, 409, 429, 503),
    summary="Create an account",
)
async def register(
    body: RegisterRequest, request: Request, limiter: Limiter, service: Service
) -> Envelope[UserProfile]:
    """201 with the new ``UserProfile``; no token is issued. 3 per hour per IP."""
    await limiter.check_register(request)
    return Envelope(data=await service.register(body))


@router.post(
    "/login",
    response_model=Envelope[TokenPair],
    responses=_errors(400, 401, 403, 429, 503),
    summary="Sign in",
)
async def login(
    body: LoginRequest, request: Request, limiter: Limiter, service: Service
) -> Envelope[TokenPair]:
    """200 with a ``TokenPair``. 5 per minute and 20 per hour per IP + account,
    counted before the credentials are checked, unknown emails included."""
    await limiter.check_login(request, body.email)
    user_agent = request.headers.get("user-agent")
    return Envelope(data=await service.login(body, user_agent=user_agent))


@router.post(
    "/refresh",
    response_model=Envelope[TokenPair],
    responses=_errors(400, 401, 429, 503),
    summary="Renew the session",
)
async def refresh(
    body: RefreshRequest, request: Request, limiter: Limiter, service: Service
) -> Envelope[TokenPair]:
    """200 with a rotated ``TokenPair``. The token is verified first; then the
    limit of 30 per hour per user applies, before the database (S6-D9)."""
    claims = service.verify_refresh_token(body)
    await limiter.check_refresh(claims)
    user_agent = request.headers.get("user-agent")
    return Envelope(data=await service.refresh(claims, user_agent=user_agent))
