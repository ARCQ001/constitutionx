"""Scenario Engine dependencies — one service per request (also composed by Role Play,
ADR 0018)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.runtime import AiRuntime
from app.api.v1.ai_teacher.dependencies import get_ai_runtime, get_settings_state
from app.core.config import Settings
from app.core.deps import get_db_session, get_redis
from app.core.redis import RedisClient
from app.services.scenario_service import ScenarioService


def get_scenario_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_state)],
    redis: Annotated[RedisClient, Depends(get_redis)],
    runtime: Annotated[AiRuntime | None, Depends(get_ai_runtime)],
) -> ScenarioService:
    return ScenarioService(session, settings, redis, runtime)
