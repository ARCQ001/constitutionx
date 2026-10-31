"""AI Teacher endpoints — §9.7 (spec v3.5), §15, §16.3, REQ-API-005, ADR 0016.

Thin, per §7.2: authentication (401), validation (400), the §9.6 limit, then the service.
``POST /messages`` counts against "AI Teacher" (20/hour, 200/day); ``POST /documents``
against "AI Teacher documents" (5/day) and is read as a streamed ``application/pdf`` body
capped at ``DOCUMENT_MAX_BYTES``: an oversized body is refused before it is held in full.
Reads count against "Content reads". Responses keep ``Cache-Control: no-store``.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from app.api.v1.ai_teacher.dependencies import Queue, Runtime, Service
from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.api.v1.role_play.routes import Limiter
from app.core.errors import AppError, ErrorCode
from app.schemas.ai_teacher import (
    DocumentDetail,
    DocumentView,
    MessageRequest,
    Reply,
    ReportRequest,
    ReportView,
    ThreadItem,
    ThreadView,
)
from app.schemas.envelope import Envelope, ErrorDetail

router = APIRouter(prefix="/ai-teacher", tags=["ai-teacher"])

ItemId = Annotated[uuid.UUID, Path(alias="id")]
_FILENAME = re.compile(r'^[^\\/:*?"<>|\x00-\x1f]{1,120}\.pdf$', re.IGNORECASE)


@router.post(
    "/messages",
    status_code=201,
    response_model=Envelope[Reply],
    responses=error_responses(400, 401, 404, 422, 429, 502, 503, 504),
    summary="Ask the AI Teacher",
)
async def ask(
    principal: CurrentPrincipal, body: MessageRequest, limiter: Limiter, service: Service
) -> Envelope[Reply]:
    await limiter.check_ai_teacher(principal.user_id)
    reply = await service.ask(principal.user_id, body.thread_id, body.message, body.document_ids)
    return Envelope(data=reply)


@router.get(
    "/threads",
    response_model=Envelope[list[ThreadItem]],
    responses=error_responses(401, 429, 503),
    summary="The caller's conversations",
)
async def threads(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[ThreadItem]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.threads(principal.user_id))


@router.get(
    "/threads/{id}",
    response_model=Envelope[ThreadView],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="One of the caller's conversations",
)
async def thread(
    principal: CurrentPrincipal, thread_id: ItemId, limiter: Limiter, service: Service
) -> Envelope[ThreadView]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.thread(principal.user_id, thread_id))


@router.delete(
    "/threads/{id}",
    status_code=204,
    responses=error_responses(400, 401, 404, 429, 503),
    summary="Delete a conversation",
)
async def delete_thread(
    principal: CurrentPrincipal, thread_id: ItemId, limiter: Limiter, service: Service
) -> Response:
    await limiter.check_content_read(principal.user_id)
    await service.delete_thread(principal.user_id, thread_id)
    return Response(status_code=204)


@router.post(
    "/messages/{id}/report",
    status_code=201,
    response_model=Envelope[ReportView],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="Report an AI answer (REQ-PLAY-018)",
)
async def report(
    principal: CurrentPrincipal,
    message_id: ItemId,
    body: ReportRequest,
    limiter: Limiter,
    service: Service,
) -> Envelope[ReportView]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.report(principal.user_id, message_id, body.reason))


def _invalid(field: str, issue: str) -> AppError:
    return AppError(ErrorCode.VALIDATION_FAILED, details=[ErrorDetail(field=field, issue=issue)])


async def _read_capped(request: Request, limit: int) -> bytes:
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/pdf":
        raise _invalid("body", "must be application/pdf")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise _invalid("body", "larger than the upload limit")
    parts: list[bytes] = []
    size = 0
    async for part in request.stream():
        size += len(part)
        if size > limit:
            raise _invalid("body", "larger than the upload limit")
        parts.append(part)
    return b"".join(parts)


@router.post(
    "/documents",
    status_code=202,
    response_model=Envelope[DocumentView],
    responses=error_responses(400, 401, 429, 503),
    summary="Upload a PDF for the AI Teacher (processed in the background)",
)
async def upload(
    principal: CurrentPrincipal,
    request: Request,
    response: Response,
    limiter: Limiter,
    service: Service,
    queue: Queue,
    filename: Annotated[str, Query(min_length=5, max_length=124)],
) -> Envelope[DocumentView]:
    if not _FILENAME.match(filename):
        raise _invalid("filename", "must be a plain file name ending in .pdf")
    await limiter.check_ai_document(principal.user_id)
    content = await _read_capped(request, request.app.state.settings.document_max_bytes)
    if not content:
        raise _invalid("body", "must not be empty")
    sha256 = hashlib.sha256(content).hexdigest()
    allowed = request.app.state.settings.document_allowed_hashes
    if allowed is not None and sha256 not in allowed:
        # Test-fixture guard: refused before staging, so nothing is extracted or sent anywhere.
        raise _invalid("body", "is not one of the approved test fixtures")
    view, created = await service.upload(principal.user_id, filename, content, sha256, queue)
    if not created:
        response.status_code = 200
    return Envelope(data=view, meta={"duplicate": not created})


@router.get(
    "/documents",
    response_model=Envelope[list[DocumentView]],
    responses=error_responses(401, 429, 503),
    summary="The caller's documents",
)
async def documents(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[DocumentView]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.documents(principal.user_id))


@router.get(
    "/documents/{id}",
    response_model=Envelope[DocumentDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="One of the caller's documents, with its page states",
)
async def document(
    principal: CurrentPrincipal, document_id: ItemId, limiter: Limiter, service: Service
) -> Envelope[DocumentDetail]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.document(principal.user_id, document_id))


@router.delete(
    "/documents/{id}",
    status_code=204,
    responses=error_responses(400, 401, 404, 429, 503),
    summary="Delete a document, its chunks and its vectors",
)
async def delete_document(
    principal: CurrentPrincipal,
    document_id: ItemId,
    limiter: Limiter,
    service: Service,
    queue: Queue,
    runtime: Runtime,
) -> Response:
    await limiter.check_content_read(principal.user_id)
    store = runtime.store if runtime is not None else None
    await service.delete(principal.user_id, document_id, queue, store)
    return Response(status_code=204)
