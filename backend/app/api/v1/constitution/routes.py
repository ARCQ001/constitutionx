"""Whole-Constitution Learn endpoints — ADR 0019 (proposed); §9.4, §9.6.

Thin, per §7.2, in the order of the other content reads: ``CurrentPrincipal`` first (a request
without a valid session is a 401 whatever else is wrong), then validation (a 400 never counts
against the limit), then the §9.6 limit, then the service. Reads share the "Content reads"
limit; bookmark writes use the "Progress writes" limit. Only served content leaves the service,
and only ``POST .../summary`` calls an AI model, on the user's tap: reading, navigation and
search work without Gemini quota.

Responses keep ``Cache-Control: no-store`` (REQ-SEC-011): the app's offline copy is its own
cache, labelled with the edition, not an HTTP cache.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.runtime import AiRuntime
from app.api.v1.ai_teacher.dependencies import get_ai_runtime, get_settings_state
from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.core.config import Settings
from app.core.deps import get_db_session, get_rate_limiter, get_redis
from app.core.pagination import reject_unexpected_params
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from app.db.models.enums import ContentType
from app.repositories.constitution_repo import ConstitutionRepository
from app.schemas.constitution import (
    ArticleReading,
    BookmarkOut,
    ExplanationOut,
    OfflinePack,
    Outline,
    SearchResults,
    UnitDetail,
    UnitExplanationOut,
)
from app.schemas.envelope import Envelope
from app.services.article_summary_service import ArticleSummary, ArticleSummaryService, Language
from app.services.constitution_service import ConstitutionService

router = APIRouter(tags=["constitution"])

QUERY_MAX_LENGTH = 100


def get_constitution_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConstitutionService:
    return ConstitutionService(ConstitutionRepository(session))


# Module level: postponed annotations resolve only names FastAPI can see here.
Service = Annotated[ConstitutionService, Depends(get_constitution_service)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ItemId = Annotated[uuid.UUID, Path(alias="id")]
BookmarkType = Literal["article", "constitution_node"]


def _no_params(request: Request) -> None:
    reject_unexpected_params(request, set())


NoParams = Annotated[None, Depends(_no_params)]


@router.get(
    "/constitution",
    response_model=Envelope[Outline],
    responses=error_responses(400, 401, 429, 503),
    summary="The Constitution's outline in printed order",
)
async def get_outline(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[Outline]:
    """200 with the edition and every served unit and Article, in printed order."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.outline())


@router.get(
    "/constitution/offline",
    response_model=Envelope[OfflinePack],
    responses=error_responses(400, 401, 429, 503),
    summary="Everything served, for reading offline",
)
async def get_offline_pack(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[OfflinePack]:
    """200 with the outline and every served Article, unit and explanation: one content read,
    so a download never runs into the per-minute limit."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.offline_pack())


@router.get(
    "/constitution/units/{id}",
    response_model=Envelope[UnitDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="A Part, Chapter, Schedule, the Preamble or an Appendix",
)
async def get_unit(
    principal: CurrentPrincipal, unit_id: ItemId, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[UnitDetail]:
    """200 with the unit's text, layout, pages and place; 404 if it is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.unit(unit_id))


@router.get(
    "/constitution/articles/{id}",
    response_model=Envelope[ArticleReading],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="An Article for reading",
)
async def get_article_reading(
    principal: CurrentPrincipal,
    article_id: ItemId,
    _: NoParams,
    limiter: Limiter,
    service: Service,
) -> Envelope[ArticleReading]:
    """200 with the official text, its layout, pages, place, neighbours and mentioned
    provisions; 404 ``ARTICLE_NOT_FOUND`` if it is not served. Opening it records nothing."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.article(article_id))


@router.get(
    "/constitution/articles/{id}/explanation",
    response_model=Envelope[ExplanationOut],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="The reviewed explanation of an Article",
)
async def get_explanation(
    principal: CurrentPrincipal,
    article_id: ItemId,
    _: NoParams,
    limiter: Limiter,
    service: Service,
) -> Envelope[ExplanationOut]:
    """200 with the served explanation; 404 if the Article or its explanation is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.explanation(article_id))


@router.get(
    "/constitution/units/{id}/explanation",
    response_model=Envelope[UnitExplanationOut],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="The reviewed explanation of the Preamble, a Schedule or a Schedule part",
)
async def get_unit_explanation(
    principal: CurrentPrincipal,
    node_id: ItemId,
    _: NoParams,
    limiter: Limiter,
    service: Service,
) -> Envelope[UnitExplanationOut]:
    """200 with the served explanation; 404 if the unit or its explanation is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.unit_explanation(node_id))


def _search_query(
    request: Request, q: Annotated[str, Query(min_length=1, max_length=QUERY_MAX_LENGTH)]
) -> str:
    reject_unexpected_params(request, {"q"})
    return q


@router.get(
    "/constitution/search",
    response_model=Envelope[SearchResults],
    responses=error_responses(400, 401, 429, 503),
    summary="Search by Article number, title and text",
)
async def search(
    principal: CurrentPrincipal,
    q: Annotated[str, Depends(_search_query)],
    limiter: Limiter,
    service: Service,
) -> Envelope[SearchResults]:
    """200 with up to 50 hits: the exact Article number first, then other Articles with the
    same number and a letter, then title and text matches in printed order."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.search(q))


@router.get(
    "/bookmarks",
    response_model=Envelope[list[BookmarkOut]],
    responses=error_responses(400, 401, 429, 503),
    summary="My Learn bookmarks",
)
async def list_bookmarks(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[list[BookmarkOut]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.bookmarks(principal.user_id))


@router.put(
    "/bookmarks/{content_type}/{id}",
    response_model=Envelope[BookmarkOut],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="Bookmark an Article or a unit (idempotent)",
)
async def put_bookmark(
    principal: CurrentPrincipal,
    content_type: BookmarkType,
    content_id: ItemId,
    _: NoParams,
    limiter: Limiter,
    service: Service,
) -> Envelope[BookmarkOut]:
    await limiter.check_progress_write(principal.user_id)
    return Envelope(
        data=await service.add_bookmark(principal.user_id, ContentType(content_type), content_id)
    )


@router.delete(
    "/bookmarks/{content_type}/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 429, 503),
    summary="Remove a bookmark (idempotent)",
)
async def delete_bookmark(
    principal: CurrentPrincipal,
    content_type: BookmarkType,
    content_id: ItemId,
    _: NoParams,
    limiter: Limiter,
    service: Service,
) -> Response:
    await limiter.check_progress_write(principal.user_id)
    await service.remove_bookmark(principal.user_id, ContentType(content_type), content_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class SummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Language = "en"


def get_article_summary_service(
    service: Service,
    settings: Annotated[Settings, Depends(get_settings_state)],
    redis: Annotated[RedisClient, Depends(get_redis)],
    runtime: Annotated[AiRuntime | None, Depends(get_ai_runtime)],
    limiter: Limiter,
) -> ArticleSummaryService:
    return ArticleSummaryService(service, settings, redis, runtime, limiter)


@router.post(
    "/constitution/articles/{id}/summary",
    response_model=Envelope[ArticleSummary],
    responses=error_responses(400, 401, 404, 429, 503, 504),
    summary="Summarize with AI: an explanation of the Article, generated on request",
)
async def summarize_article(
    principal: CurrentPrincipal,
    article_id: ItemId,
    body: SummaryRequest,
    limiter: Limiter,
    summaries: Annotated[ArticleSummaryService, Depends(get_article_summary_service)],
) -> Envelope[ArticleSummary]:
    """200 with the summary (``cached`` when it was generated before). Only this route calls
    the model, and only when the user asks; a cached summary costs no model call. The per-user
    AI limit is checked only before a model call; 429 when it, or the daily ceiling, is reached.
    """
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await summaries.summarize(principal.user_id, article_id, body.language))
