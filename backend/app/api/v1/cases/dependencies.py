"""Cases dependencies — §9.4, §9.8 (REQ-API-006, REQ-API-013); ADR 0012.

``case_list_query`` validates a ``GET /cases`` request at the boundary, before
any query runs and before the content-read limit counts it. The allow-list
(§9.8) is:

- filter ``year`` (an integer; bounded to the ``case.year`` column's range, so
  a value the database cannot hold is a 400, never a 500);
- sorts ``name`` (the default), ``-name``, ``year`` and ``-year``;
- ``page`` and ``page_size`` (§9.4).

Anything else, a repeated parameter or a value outside its allow-list is 400
``VALIDATION_FAILED``; the value is never echoed.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.cases_repo import CasesRepository
from app.services.cases_service import CaseListQuery, CasesService

#: ``case.year`` is a PostgreSQL ``INTEGER`` (§10.2, migration 0002).
YEAR_MIN, YEAR_MAX = -(2**31), 2**31 - 1
CaseSort = Literal["name", "-name", "year", "-year"]
CASE_PARAMS = PAGE_PARAMS | {"year", "sort"}


def get_cases_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CasesService:
    """One service per request, over the request's database session."""
    return CasesService(CasesRepository(session))


def case_list_query(
    request: Request,
    page: Annotated[PageParams, Depends(page_params)],
    year: Annotated[int | None, Query(ge=YEAR_MIN, le=YEAR_MAX)] = None,
    sort: Annotated[CaseSort, Query()] = "name",
) -> CaseListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, CASE_PARAMS)
    return CaseListQuery(
        page=page, year=year, sort=sort.removeprefix("-"), descending=sort.startswith("-")
    )


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[CasesService, Depends(get_cases_service)]
ListQuery = Annotated[CaseListQuery, Depends(case_list_query)]
