"""Progress and gamification dependencies — §9.4, §9.5, §24.

``progress_list_query`` validates ``GET /progress`` at the boundary: ``page``,
``page_size`` and one optional ``content_type`` filter (``article``, ``learn_module`` or
``quiz``). Anything else, a repeated parameter or a bad value is 400
``VALIDATION_FAILED``; the value is never echoed.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session, get_redis
from app.core.idempotency import ResultCache
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.core.redis import RedisClient
from app.repositories.gamification_repo import GamificationRepository
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.progress_repo import ProgressRepository
from app.schemas.progress import ContentTerm
from app.services.gamification_service import GamificationService
from app.services.progress_service import ProgressListQuery, ProgressService

_LIST_PARAMS = PAGE_PARAMS | {"content_type"}


def get_gamification_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> GamificationService:
    return GamificationService(GamificationRepository(session))


def get_result_cache(
    redis: Annotated[RedisClient, Depends(get_redis)],
) -> ResultCache:
    return ResultCache(redis)


def get_progress_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    gamification: Annotated[GamificationService, Depends(get_gamification_service)],
    cache: Annotated[ResultCache, Depends(get_result_cache)],
) -> ProgressService:
    """One service per request, over the request's database session."""
    return ProgressService(
        session,
        ProgressRepository(session),
        gamification,
        IdempotencyRepository(session),
        cache,
    )


def progress_list_query(
    request: Request,
    page: Annotated[PageParams, Depends(page_params)],
    content_type: Annotated[ContentTerm | None, Query()] = None,
) -> ProgressListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, _LIST_PARAMS)
    return ProgressListQuery(page=page, content_type=content_type)


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[ProgressService, Depends(get_progress_service)]
Gamification = Annotated[GamificationService, Depends(get_gamification_service)]
ListQuery = Annotated[ProgressListQuery, Depends(progress_list_query)]
