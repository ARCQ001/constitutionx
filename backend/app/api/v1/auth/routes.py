"""Authentication endpoints — §9.7 (REQ-API-012); ADR 0011 (K1, K2, C6, C8);
Stage 5 decision S5-D1; Stage 6 decision S6-D9; Stage 7 decisions S7-D4, S7-D7;
Stage 8 decisions S8-D2 to S8-D5.

Thin, per §7.2: FastAPI validates the body first, so a malformed request is a
400 that never reaches the rate limiter; the route then applies the §9.6 limit,
which records its decision for the ``X-RateLimit-*`` headers, and delegates.
Refresh is limited per user, so its token is verified first and the limit
applies before the database. Logout and ``/me`` are bearer-protected through
``CurrentPrincipal``, which runs before the body is validated; logout and
``GET``/``PATCH /me`` have no §9.6 limit (L13). ``DELETE /me`` also takes the
password, and every attempt counts against the sign-in limit for the account's
stored email, applied before any password work (S8-D6, S8-D14). ``/me`` takes
identity from the principal only, and its 401s all name the Bearer scheme
(S8-D5). ``POST /deletion/cancel`` restores a pending-deletion account with
its sign-in credentials (§47.1): no bearer, since the deletion revoked every
session, and the sign-in limit for the email given applies before any
password work, as for login. Every error is an ``AppError`` rendered by the
shared handlers.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.dependencies import CurrentPrincipal, Service, bearer_challenge
from app.core.deps import get_db_session, get_rate_limiter, get_redis
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from app.schemas.auth import (
    CancelDeletionRequest,
    DeleteAccountRequest,
    DeletionRequested,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UpdateProfileRequest,
    UserProfile,
)
from app.schemas.envelope import Envelope, ErrorEnvelope
from app.services.account_export_service import export_account

router = APIRouter(prefix="/auth", tags=["auth"])


# Module level: postponed annotations resolve only names FastAPI can see here.
# The service provider lives with the authentication dependencies.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]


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
    "/deletion/cancel",
    response_model=Envelope[TokenPair],
    responses=_errors(400, 401, 403, 409, 429, 503),
    summary="Cancel a pending account deletion",
)
async def cancel_deletion(
    body: CancelDeletionRequest, request: Request, limiter: Limiter, service: Service
) -> Envelope[TokenPair]:
    """200 with a new ``TokenPair`` once the account is active again. The sign-in
    limit counts every attempt, unknown emails included, before the password is
    checked. 409 if the account is already active; 403 if it is disabled or its
    deletion window has passed."""
    await limiter.check_login(request, body.email)
    user_agent = request.headers.get("user-agent")
    return Envelope(data=await service.cancel_deletion(body, user_agent=user_agent))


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


@router.post(
    "/logout",
    status_code=204,
    response_class=Response,
    responses=_errors(400, 401, 403, 503),
    summary="Sign out",
)
async def logout(body: LogoutRequest, principal: CurrentPrincipal, service: Service) -> Response:
    """204, no body. Bearer-protected: the access token is denylisted for the rest
    of its life and the presented refresh token's chain is revoked (S7-D7, S7-D8)."""
    await service.logout(principal, body)
    return Response(status_code=204)


@router.get(
    "/me",
    response_model=Envelope[UserProfile],
    responses=_errors(401, 503),
    summary="Your profile",
)
async def me(principal: CurrentPrincipal, service: Service) -> Envelope[UserProfile]:
    """200 with the caller's ``UserProfile``, read again from the database (S8-D2)."""
    async with bearer_challenge():
        return Envelope(data=await service.me(principal))


@router.get(
    "/me/export",
    response_model=Envelope[dict[str, Any]],
    responses=_errors(401, 429, 503),
    summary="Export your data",
)
async def export_me(
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[RedisClient, Depends(get_redis)],
) -> Envelope[dict[str, Any]]:
    """200 with the caller's own data (REQ-ACC-008, spec v3.5 C9); one export per 24 hours,
    a second is 429 with ``Retry-After``."""
    async with bearer_challenge():
        return Envelope(data=await export_account(session, redis, principal.user_id))


@router.patch(
    "/me",
    response_model=Envelope[UserProfile],
    responses=_errors(400, 401, 503),
    summary="Update your profile",
)
async def update_profile(
    body: UpdateProfileRequest, principal: CurrentPrincipal, service: Service
) -> Envelope[UserProfile]:
    """200 with the updated ``UserProfile``. Only the fields sent change (S8-D3);
    an account no longer active is a 401 and nothing is written (S8-D4)."""
    async with bearer_challenge():
        return Envelope(data=await service.update_profile(principal, body))


@router.delete(
    "/me",
    status_code=202,
    response_model=Envelope[DeletionRequested],
    responses=_errors(400, 401, 429, 503),
    summary="Request account deletion",
)
async def request_deletion(
    body: DeleteAccountRequest,
    request: Request,
    principal: CurrentPrincipal,
    limiter: Limiter,
    service: Service,
) -> Envelope[DeletionRequested]:
    """202 with the deletion receipt; every session of the account ends (B2, D7).
    The sign-in limit for the stored email counts every attempt, before the
    password is checked (D6, S8-D6, S8-D14)."""
    async with bearer_challenge():
        await limiter.check_login(request, await service.account_email(principal))
        return Envelope(data=await service.request_deletion(principal, body))
