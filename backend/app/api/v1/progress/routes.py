"""Progress endpoints — §9.7 ``POST /progress/events``, ``GET /progress``; §24.

Thin, per §7.2. ``CurrentPrincipal`` runs first, so a request without a valid session
is 401 whatever else is wrong with it; identity comes only from it. The request is then
validated (400, never echoing a value).

- ``POST /progress/events`` takes one event and an ``Idempotency-Key`` (REQ-API-009) and
  answers 200 with the item's state and what the event earned. ``meta.replayed`` is true
  when the key and payload repeat an earlier request: the original result is returned
  and nothing is applied again. After authentication and validation, the
  "Progress writes" limit (120 per minute and 1,000 per hour per user, spec v3.4 §9.6)
  is checked before the idempotency lookup, so replays count; over it is 429
  ``RATE_LIMITED`` with ``Retry-After`` and the ``X-RateLimit-*`` headers.
- ``GET /progress`` is a §9.4 page of the caller's own items, counted against the
  "Content reads" limit like every other per-user read.

Responses keep ``Cache-Control: no-store`` (REQ-SEC-011).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.progress.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.idempotency import idempotency_key
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope, PageEnvelope
from app.schemas.progress import ProgressEventRequest, ProgressEventResult, ProgressItemOut

router = APIRouter(prefix="/progress", tags=["progress"])

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
Key = Annotated[str, Depends(idempotency_key)]


@router.post(
    "/events",
    response_model=Envelope[ProgressEventResult],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="Record a progress event",
)
async def record_progress_event(
    principal: CurrentPrincipal,
    key: Key,
    event: ProgressEventRequest,
    limiter: Limiter,
    service: Service,
) -> Envelope[ProgressEventResult]:
    """200 with the item's state; 404 ``RESOURCE_NOT_FOUND`` for content not served;
    409 ``CONFLICT_IDEMPOTENCY_KEY_REUSED`` for a key sent with another payload."""
    await limiter.check_progress_write(principal.user_id)
    recorded = await service.record(principal.user_id, key, event)
    return Envelope(data=recorded.result, meta={"replayed": recorded.replayed})


@router.get(
    "",
    response_model=PageEnvelope[ProgressItemOut],
    responses=error_responses(400, 401, 429, 503),
    summary="The caller's progress",
)
async def list_progress(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[ProgressItemOut]:
    """200 with one page of the caller's progress items, latest change first."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_items(principal.user_id, query)
