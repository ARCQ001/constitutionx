"""Institutions dependencies — §9.4, §9.8 (REQ-API-006, REQ-API-013); ADR 0012.

``institution_list_query`` validates a ``GET /institutions`` request at the
boundary, before any query runs and before the content-read limit counts it.
The allow-list (§9.8) has no filter: sorts ``name`` (the default) and
``-name``, and ``page`` and ``page_size`` (§9.4). Anything else, a repeated
parameter or a sort outside the allow-list is 400 ``VALIDATION_FAILED``; the
value is never echoed.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.institutions_repo import InstitutionsRepository
from app.services.institutions_service import InstitutionListQuery, InstitutionsService

InstitutionSort = Literal["name", "-name"]
INSTITUTION_PARAMS = PAGE_PARAMS | {"sort"}


def get_institutions_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> InstitutionsService:
    """One service per request, over the request's database session."""
    return InstitutionsService(InstitutionsRepository(session))


def institution_list_query(
    request: Request,
    page: Annotated[PageParams, Depends(page_params)],
    sort: Annotated[InstitutionSort, Query()] = "name",
) -> InstitutionListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, INSTITUTION_PARAMS)
    return InstitutionListQuery(page=page, descending=sort == "-name")


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[InstitutionsService, Depends(get_institutions_service)]
ListQuery = Annotated[InstitutionListQuery, Depends(institution_list_query)]
