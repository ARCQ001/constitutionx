"""AI Teacher dependencies — one service per request; the AI runtime is built on first use."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import AiUnavailable
from app.ai.runtime import AiRuntime, build_runtime
from app.core.config import Settings
from app.core.deps import get_db_session, get_redis
from app.core.redis import RedisClient
from app.services.ai_teacher_service import AiTeacherService
from app.workers.queue import JobQueue


def get_settings_state(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_ai_runtime(request: Request) -> AiRuntime | None:
    """The app's providers, built once when an AI switch is on; None when unavailable."""
    state = request.app.state
    settings: Settings = state.settings
    enabled = (
        settings.ai_teacher_enabled or settings.ai_documents_enabled or settings.scenario_ai_enabled
    )
    if state.ai_runtime is None and enabled:
        try:
            state.ai_runtime = build_runtime(settings, state.redis)
        except AiUnavailable:
            return None
    runtime: AiRuntime | None = state.ai_runtime
    return runtime


def get_job_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.job_queue
    return queue


def get_ai_teacher_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_state)],
    redis: Annotated[RedisClient, Depends(get_redis)],
    runtime: Annotated[AiRuntime | None, Depends(get_ai_runtime)],
) -> AiTeacherService:
    return AiTeacherService(session, settings, redis, runtime)


Service = Annotated[AiTeacherService, Depends(get_ai_teacher_service)]
Runtime = Annotated[AiRuntime | None, Depends(get_ai_runtime)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]
