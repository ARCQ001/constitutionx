"""Role Play dependencies — one service per request, over the request's database session."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.ai_teacher.dependencies import get_settings_state
from app.api.v1.progress.dependencies import get_gamification_service, get_result_cache
from app.api.v1.scenarios.dependencies import get_scenario_service
from app.core.config import Settings
from app.core.deps import get_db_session
from app.core.idempotency import ResultCache
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.role_play_repo import RolePlayRepository
from app.services.gamification_service import GamificationService
from app.services.role_play_service import RolePlayService
from app.services.scenario_service import ScenarioService


def get_role_play_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    gamification: Annotated[GamificationService, Depends(get_gamification_service)],
    cache: Annotated[ResultCache, Depends(get_result_cache)],
    settings: Annotated[Settings, Depends(get_settings_state)],
    scenarios: Annotated[ScenarioService, Depends(get_scenario_service)],
) -> RolePlayService:
    return RolePlayService(
        session,
        RolePlayRepository(session),
        gamification,
        IdempotencyRepository(session),
        cache,
        settings,
        scenarios,
    )


Service = Annotated[RolePlayService, Depends(get_role_play_service)]
