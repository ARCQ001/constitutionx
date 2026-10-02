"""Concepts dependencies — §9.4, §9.8 (REQ-API-006, REQ-API-013); ADR 0012.

``concept_list_query`` validates a ``GET /concepts`` request at the boundary,
before any query runs and before the content-read limit counts it. The
allow-list (§9.8) has no filter: sorts ``name`` (the default) and ``-name``,
and ``page`` and ``page_size`` (§9.4). Anything else, a repeated parameter or
a sort outside the allow-list is 400 ``VALIDATION_FAILED``; the value is never
echoed.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.concepts_repo import ConceptsRepository
from app.services.concepts_service import ConceptListQuery, ConceptsService

ConceptSort = Literal["name", "-name"]
CONCEPT_PARAMS = PAGE_PARAMS | {"sort"}


def get_concepts_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConceptsService:
    """One service per request, over the request's database session."""
    return ConceptsService(ConceptsRepository(session))


def concept_list_query(
    request: Request,
    page: Annotated[PageParams, Depends(page_params)],
    sort: Annotated[ConceptSort, Query()] = "name",
) -> ConceptListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, CONCEPT_PARAMS)
    return ConceptListQuery(page=page, descending=sort == "-name")


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[ConceptsService, Depends(get_concepts_service)]
ListQuery = Annotated[ConceptListQuery, Depends(concept_list_query)]
