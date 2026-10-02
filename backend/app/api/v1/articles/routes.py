"""Articles Explorer endpoints — §9.7 (REQ-API-012), §9.8 (REQ-API-013); ADR 0012.

Thin, per §7.2. Both routes are bearer-protected through ``CurrentPrincipal``,
which runs first, so a request without a valid session is a 401 whatever else
is wrong with it. The request is then validated (``ListQuery``, or the ``{id}``
path parameter): a 400 never counts against the limit. The §9.6 "Content reads"
limit, 300 per minute per user, applies next, before the content query, and
records its decision for the ``X-RateLimit-*`` headers. Only served Articles —
``verified`` and not superseded — ever leave the service (REQ-CNT-003).

Responses keep the default ``Cache-Control: no-store`` (REQ-SEC-011). Caching
is deferred to the offline cache (§31; ADR 0012, OA10).

The OpenAPI document names the 400 ``VALIDATION_FAILED`` envelope and a
``default`` error response, so FastAPI does not advertise the 422 these routes
never return (Phase 2 evidence, observation 6).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from app.api.v1.articles.dependencies import ListQuery, Service
from app.api.v1.auth.dependencies import CurrentPrincipal
from app.core.deps import get_rate_limiter
from app.core.rate_limit import RateLimiter
from app.schemas.articles import ArticleDetail, ArticleListItem
from app.schemas.envelope import Envelope, ErrorEnvelope, PageEnvelope

router = APIRouter(prefix="/articles", tags=["articles"])

# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ArticleId = Annotated[uuid.UUID, Path(alias="id")]


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    responses: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorEnvelope} for status in statuses
    }
    responses["default"] = {"model": ErrorEnvelope, "description": "Any other error (§9.2)"}
    return responses


@router.get(
    "",
    response_model=PageEnvelope[ArticleListItem],
    responses=_errors(400, 401, 429, 503),
    summary="List Articles",
)
async def list_articles(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[ArticleListItem]:
    """200 with one page of served Articles, list fields only (REQ-API-008)."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_articles(query)


@router.get(
    "/{id}",
    response_model=Envelope[ArticleDetail],
    responses=_errors(400, 401, 404, 429, 503),
    summary="An Article",
)
async def get_article(
    principal: CurrentPrincipal, article_id: ArticleId, limiter: Limiter, service: Service
) -> Envelope[ArticleDetail]:
    """200 with the Article and its source; 404 ``ARTICLE_NOT_FOUND`` if it is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_article(article_id))
