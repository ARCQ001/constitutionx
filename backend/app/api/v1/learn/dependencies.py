"""Learn dependencies — §9.4 (REQ-API-006); ADR 0013 ("API contract").

``learn_module_list_query`` validates a ``GET /learn/modules`` request at the boundary,
before any query runs and before the content-read limit counts it. The allow-list is
``page`` and ``page_size`` only (§9.4): no filters and no sorts. Anything else, a
repeated parameter or an out-of-range value is 400 ``VALIDATION_FAILED``; the value is
never echoed.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.learn_repo import LearnRepository
from app.services.learn_service import LearnModuleListQuery, LearnService


def get_learn_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LearnService:
    """One service per request, over the request's database session."""
    return LearnService(LearnRepository(session))


def learn_module_list_query(
    request: Request, page: Annotated[PageParams, Depends(page_params)]
) -> LearnModuleListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, PAGE_PARAMS)
    return LearnModuleListQuery(page=page)


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[LearnService, Depends(get_learn_service)]
ListQuery = Annotated[LearnModuleListQuery, Depends(learn_module_list_query)]
