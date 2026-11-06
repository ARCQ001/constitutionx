"""Scenario Engine endpoints — §9.7 (``POST /scenarios/analyze``, ``GET /scenarios``,
``GET /scenarios/{id}``), §18, REQ-API-005.

Thin, per §7.2: authentication, validation, the §9.6 limit ("Scenario Engine" 15/hour for an
analysis; "Content reads" for lists), then the service.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.api.v1.role_play.routes import Limiter
from app.api.v1.scenarios.dependencies import get_scenario_service
from app.schemas.envelope import Envelope
from app.schemas.scenario import AnalyzeRequest, AnalyzeResponse, ScenarioDetail, ScenarioItem
from app.services.scenario_service import ScenarioService

router = APIRouter(prefix="/scenarios", tags=["scenarios"])
ItemId = Annotated[uuid.UUID, Path(alias="id")]


Service = Annotated[ScenarioService, Depends(get_scenario_service)]


@router.get(
    "",
    response_model=Envelope[list[ScenarioItem]],
    responses=error_responses(401, 429, 503),
    summary="Reviewed scenarios",
)
async def scenarios(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[ScenarioItem]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.served_list())


@router.get(
    "/{id}",
    response_model=Envelope[ScenarioDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="One reviewed scenario and the facts it depends on",
)
async def scenario(
    principal: CurrentPrincipal, scenario_id: ItemId, limiter: Limiter, service: Service
) -> Envelope[ScenarioDetail]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.detail(scenario_id))


@router.post(
    "/analyze",
    response_model=Envelope[AnalyzeResponse],
    responses=error_responses(400, 401, 404, 429, 503, 504),
    summary="Analyse a situation against a reviewed scenario",
)
async def analyze(
    principal: CurrentPrincipal, body: AnalyzeRequest, limiter: Limiter, service: Service
) -> Envelope[AnalyzeResponse]:
    await limiter.check_scenario(principal.user_id)
    return Envelope(data=await service.analyze(principal.user_id, body.scenario_id, body.situation))
