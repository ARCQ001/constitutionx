"""Articles dependencies — §9.4, §9.8 (REQ-API-006, REQ-API-013); ADR 0012.

``article_list_query`` validates a ``GET /articles`` request at the boundary,
before any query runs and before the content-read limit counts it, as a
malformed authentication request never reaches its limiter. The allow-list
(§9.8) is:

- filters ``part`` (``^[IVXL]+[A-Z]?$``) and ``number`` (``^[0-9]{1,3}[A-Z]{0,2}$``,
  exact match);
- sorts ``number`` (the default) and ``-number``;
- ``page`` and ``page_size`` (§9.4).

Anything else, a repeated parameter, a value outside its pattern or a sort
outside the allow-list is 400 ``VALIDATION_FAILED``; the value is never echoed.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_db_session
from app.core.pagination import PAGE_PARAMS, PageParams, page_params, reject_unexpected_params
from app.repositories.articles_repo import ArticlesRepository
from app.services.articles_service import ArticleListQuery, ArticlesService

PART_PATTERN = r"^[IVXL]+[A-Z]?$"
PART_MAX_LENGTH = 8
NUMBER_PATTERN = r"^[0-9]{1,3}[A-Z]{0,2}$"
ArticleSort = Literal["number", "-number"]
ARTICLE_PARAMS = PAGE_PARAMS | {"part", "number", "sort"}


def get_articles_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ArticlesService:
    """One service per request, over the request's database session."""
    return ArticlesService(ArticlesRepository(session))


def article_list_query(
    request: Request,
    page: Annotated[PageParams, Depends(page_params)],
    part: Annotated[str | None, Query(pattern=PART_PATTERN, max_length=PART_MAX_LENGTH)] = None,
    number: Annotated[str | None, Query(pattern=NUMBER_PATTERN)] = None,
    sort: Annotated[ArticleSort, Query()] = "number",
) -> ArticleListQuery:
    """The validated list request; 400 ``VALIDATION_FAILED`` for anything else."""
    reject_unexpected_params(request, ARTICLE_PARAMS)
    return ArticleListQuery(page=page, part=part, number=number, descending=sort == "-number")


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[ArticlesService, Depends(get_articles_service)]
ListQuery = Annotated[ArticleListQuery, Depends(article_list_query)]
