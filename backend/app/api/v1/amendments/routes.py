"""Constitution Amendment Act endpoints — migration 0014 (proposed); §9.4, §9.6.

The same order as the Constitution reads: ``CurrentPrincipal`` first, then validation, then the
§9.6 limit, then the service. Reads share the "Content reads" limit; bookmark writes use the
"Progress writes" limit. Only served Acts leave the service, and no route calls an AI model.
Responses keep ``Cache-Control: no-store`` (REQ-SEC-011): the app's offline copy is its own.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.core.deps import get_db_session, get_rate_limiter
from app.core.pagination import reject_unexpected_params
from app.core.rate_limit import RateLimiter
from app.repositories.amendment_repo import AmendmentRepository
from app.schemas.amendment import (
    ActBookmarkOut,
    ActDetail,
    ActList,
    ActOfflinePack,
    ActSearchResults,
)
from app.schemas.envelope import Envelope
from app.services.amendment_service import AmendmentService

router = APIRouter(tags=["amendment-acts"])

QUERY_MAX_LENGTH = 100


def get_amendment_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AmendmentService:
    return AmendmentService(AmendmentRepository(session))


Service = Annotated[AmendmentService, Depends(get_amendment_service)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ActId = Annotated[uuid.UUID, Path(alias="id")]


def _no_params(request: Request) -> None:
    reject_unexpected_params(request, set())


NoParams = Annotated[None, Depends(_no_params)]


def _search_query(
    request: Request, q: Annotated[str, Query(min_length=1, max_length=QUERY_MAX_LENGTH)]
) -> str:
    reject_unexpected_params(request, {"q"})
    return q


@router.get(
    "/amendment-acts",
    response_model=Envelope[ActList],
    responses=error_responses(400, 401, 429, 503),
    summary="The served Constitution Amendment Acts, in number order",
)
async def list_acts(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[ActList]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.acts())


@router.get(
    "/amendment-acts/search",
    response_model=Envelope[ActSearchResults],
    responses=error_responses(400, 401, 429, 503),
    summary="Search Acts by number, title and section text",
)
async def search_acts(
    principal: CurrentPrincipal,
    q: Annotated[str, Depends(_search_query)],
    limiter: Limiter,
    service: Service,
) -> Envelope[ActSearchResults]:
    """200 with the exact Act number first, then title matches, then section text matches."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.search(q))


@router.get(
    "/amendment-acts/offline",
    response_model=Envelope[ActOfflinePack],
    responses=error_responses(400, 401, 429, 503),
    summary="Every served Act with its sections, for reading offline",
)
async def offline_pack(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[ActOfflinePack]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.offline_pack())


@router.get(
    "/amendment-acts/bookmarks",
    response_model=Envelope[list[ActBookmarkOut]],
    responses=error_responses(400, 401, 429, 503),
    summary="My bookmarked Acts",
)
async def list_bookmarks(
    principal: CurrentPrincipal, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[list[ActBookmarkOut]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.bookmarks(principal.user_id))


@router.get(
    "/amendment-acts/{id}",
    response_model=Envelope[ActDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="One Act: enacted text, sections, Statement of Objects and Reasons, source",
)
async def get_act(
    principal: CurrentPrincipal, act_id: ActId, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[ActDetail]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.act(act_id))


@router.put(
    "/amendment-acts/{id}/bookmark",
    response_model=Envelope[ActBookmarkOut],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="Bookmark an Act (idempotent)",
)
async def put_bookmark(
    principal: CurrentPrincipal, act_id: ActId, _: NoParams, limiter: Limiter, service: Service
) -> Envelope[ActBookmarkOut]:
    await limiter.check_progress_write(principal.user_id)
    return Envelope(data=await service.add_bookmark(principal.user_id, act_id))


@router.delete(
    "/amendment-acts/{id}/bookmark",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 429, 503),
    summary="Remove an Act bookmark (idempotent)",
)
async def delete_bookmark(
    principal: CurrentPrincipal, act_id: ActId, _: NoParams, limiter: Limiter, service: Service
) -> Response:
    await limiter.check_progress_write(principal.user_id)
    await service.remove_bookmark(principal.user_id, act_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
