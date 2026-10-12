"""Quiz dependencies — §9.4, §22. ``GET /quizzes`` takes ``page`` and ``page_size`` only."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.progress.dependencies import get_gamification_service, get_result_cache
from app.core.deps import get_db_session
from app.core.idempotency import ResultCache
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.progress_repo import ProgressRepository
from app.repositories.quiz_repo import QuizRepository
from app.services.gamification_service import GamificationService
from app.services.quiz_service import QuizListQuery, QuizService


def get_quiz_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    gamification: Annotated[GamificationService, Depends(get_gamification_service)],
    cache: Annotated[ResultCache, Depends(get_result_cache)],
) -> QuizService:
    """One service per request, over the request's database session."""
    return QuizService(
        session,
        QuizRepository(session),
        ProgressRepository(session),
        gamification,
        IdempotencyRepository(session),
        cache,
    )


def quiz_list_query(
    request: Request, page: Annotated[PageParams, Depends(page_params)]
) -> QuizListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, PAGE_PARAMS)
    return QuizListQuery(page=page)


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[QuizService, Depends(get_quiz_service)]
ListQuery = Annotated[QuizListQuery, Depends(quiz_list_query)]
