"""Role Play endpoints — §9.7: ``GET /role-play/roles``, ``GET /role-play/scenarios``,
``GET /role-play/sessions/{id}``, ``POST /role-play/sessions``,
``POST /role-play/sessions/{id}/decisions``, ``POST /role-play/sessions/{id}/custom-decisions``
(ADR 0018); §19, ADR 0015.

Thin, per §7.2: bearer authentication first (401), then validation (400). Reads count
against "Content reads"; decisions against "Role-play decisions" (60 per hour per user,
§9.6), checked after validation and before the idempotency lookup, so replays count.
Responses keep ``Cache-Control: no-store`` (REQ-SEC-011). A new session or decision is 201;
a resumed session or a repeated ``Idempotency-Key`` is 200 (``meta.replayed``).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.api.v1.role_play.dependencies import Service
from app.core.deps import get_rate_limiter
from app.core.idempotency import idempotency_key
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope
from app.schemas.role_play import (
    CustomDecisionRequest,
    CustomDecisionResult,
    DecisionRequest,
    DecisionResult,
    RoleItem,
    ScenarioItem,
    SessionStart,
    SessionView,
)

router = APIRouter(prefix="/role-play", tags=["role-play"])

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
SessionId = Annotated[uuid.UUID, Path(alias="id")]
Key = Annotated[str, Depends(idempotency_key)]

_START = error_responses(400, 401, 404, 429, 503)
_START[200] = {"model": Envelope[SessionView], "description": "The active session, resumed"}
_DECIDE = error_responses(400, 401, 404, 409, 429, 503)
_DECIDE[200] = {"model": Envelope[DecisionResult], "description": "A repeat"}
_WRITE = error_responses(400, 401, 404, 409, 429, 503, 504)
_WRITE[200] = {
    "model": Envelope[CustomDecisionResult],
    "description": "A repeat (meta.replayed), or an emergency (nothing assessed or recorded)",
}


@router.get(
    "/roles",
    response_model=Envelope[list[RoleItem]],
    responses=error_responses(401, 429, 503),
    summary="Verified roles",
)
async def list_roles(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[RoleItem]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.list_roles())


@router.get(
    "/scenarios",
    response_model=Envelope[list[ScenarioItem]],
    responses=error_responses(401, 429, 503),
    summary="Served role-play scenarios",
)
async def list_scenarios(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[ScenarioItem]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.list_scenarios())


@router.get(
    "/sessions/{id}",
    response_model=Envelope[SessionView],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="One of the caller's sessions",
)
async def get_session(
    principal: CurrentPrincipal, session_id: SessionId, limiter: Limiter, service: Service
) -> Envelope[SessionView]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_session(principal.user_id, session_id))


@router.post(
    "/sessions",
    status_code=201,
    response_model=Envelope[SessionView],
    responses=_START,
    summary="Start a session, or resume the active one",
)
async def start_session(
    principal: CurrentPrincipal,
    body: SessionStart,
    response: Response,
    limiter: Limiter,
    service: Service,
) -> Envelope[SessionView]:
    await limiter.check_content_read(principal.user_id)
    started = await service.start(principal.user_id, body.scenario_id)
    if not started.created:
        response.status_code = 200
    return Envelope(data=started.session, meta={"resumed": not started.created})


@router.post(
    "/sessions/{id}/decisions",
    status_code=201,
    response_model=Envelope[DecisionResult],
    responses=_DECIDE,
    summary="Take a decision",
)
async def decide(
    principal: CurrentPrincipal,
    session_id: SessionId,
    key: Key,
    body: DecisionRequest,
    response: Response,
    limiter: Limiter,
    service: Service,
) -> Envelope[DecisionResult]:
    await limiter.check_role_play_decision(principal.user_id)
    decided = await service.decide(principal.user_id, session_id, key, body.option_id)
    if not decided.created:
        response.status_code = 200
    return Envelope(data=decided.result, meta={"replayed": not decided.created})


@router.post(
    "/sessions/{id}/custom-decisions",
    status_code=201,
    response_model=Envelope[CustomDecisionResult],
    responses=_WRITE,
    summary="Assess a written decision (ADR 0018; off by default)",
)
async def write_decision(
    principal: CurrentPrincipal,
    session_id: SessionId,
    key: Key,
    body: CustomDecisionRequest,
    response: Response,
    limiter: Limiter,
    service: Service,
) -> Envelope[CustomDecisionResult]:
    await limiter.check_scenario(principal.user_id)  # a model call: the Scenario Engine limit
    written = await service.write(principal.user_id, session_id, key, body.text)
    if not written.created:
        response.status_code = 200
    replayed = not written.created and written.result.assessment is not None
    return Envelope(data=written.result, meta={"replayed": replayed})
