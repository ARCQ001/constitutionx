"""Gamification summary — §9.7 ``GET /gamification/summary``; §23, REQ-PRG-006.

The caller's XP total (the ledger's sum, REQ-XP-003) and streak as shown today. Bearer
authentication first; no parameters (any is 400); the "Content reads" limit; no-store.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.progress.dependencies import Gamification
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.pagination import reject_unexpected_params
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope
from app.schemas.progress import GamificationSummary

router = APIRouter(prefix="/gamification", tags=["gamification"])

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]


@router.get(
    "/summary",
    response_model=Envelope[GamificationSummary],
    responses=error_responses(400, 401, 429, 503),
    summary="The caller's XP and streak",
)
async def gamification_summary(
    principal: CurrentPrincipal, request: Request, limiter: Limiter, service: Gamification
) -> Envelope[GamificationSummary]:
    """200 with the XP total and the current streak; zeros before any activity."""
    reject_unexpected_params(request, ())
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.summary(principal.user_id))
