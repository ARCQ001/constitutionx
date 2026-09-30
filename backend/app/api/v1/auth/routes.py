"""Authentication endpoints — §9.7 (REQ-API-012); ADR 0011 (K1, K2, C6);
Stage 5 decision S5-D1.

Thin, per §7.2: FastAPI validates the body first, so a malformed request is a
400 that never reaches the rate limiter; the route then applies the §9.6 limit,
which records its decision for the ``X-RateLimit-*`` headers, and delegates.
Every error is an ``AppError`` rendered by the shared handlers.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session, get_password_hasher, get_rate_limiter
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.schemas.auth import RegisterRequest, UserProfile
from app.schemas.envelope import Envelope, ErrorEnvelope
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    passwords: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> AuthService:
    """One service per request, over the request's database session."""
    return AuthService(session, passwords)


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
