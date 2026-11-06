"""Video endpoints — §9.7: ``GET /videos``, ``GET /videos/{id}``, ``POST /videos/{id}/playback``,
``PUT /videos/{id}/progress``; §20.1, §21.

Thin, per §7.2: bearer authentication first (401), then validation (400). Reads count against
"Content reads"; progress against progress writes. ``POST /playback`` returns a signed HLS
URL valid at most 15 minutes; FastAPI never streams video bytes (REQ-VID-031).
``GET /videos/{id}/captions`` returns signed caption URLs; ``GET /videos/{id}/transcript`` the
timed transcript (REQ-VID-018).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.responses import error_responses
from app.core.deps import get_db_session, get_rate_limiter, get_redis
from app.core.idempotency import idempotency_key
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from app.schemas.envelope import Envelope
from app.schemas.video import (
    CaptionTrack,
    Playback,
    ProgressRequest,
    TranscriptView,
    VideoItem,
    VideoProgressView,
)
from app.services.video_service import VideoService

router = APIRouter(prefix="/videos", tags=["videos"])


def get_video_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[RedisClient, Depends(get_redis)],
) -> VideoService:
    return VideoService(session, request.app.state.settings, redis)


Service = Annotated[VideoService, Depends(get_video_service)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
VideoId = Annotated[uuid.UUID, Path(alias="id")]
Key = Annotated[str, Depends(idempotency_key)]


@router.get(
    "",
    response_model=Envelope[list[VideoItem]],
    responses=error_responses(401, 429, 503),
    summary="Servable videos with the caller's progress",
)
async def list_videos(
    principal: CurrentPrincipal, limiter: Limiter, service: Service
) -> Envelope[list[VideoItem]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.videos(principal.user_id))


@router.get(
    "/{id}",
    response_model=Envelope[VideoItem],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="One servable video",
)
async def get_video(
    principal: CurrentPrincipal, video_id: VideoId, limiter: Limiter, service: Service
) -> Envelope[VideoItem]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get(principal.user_id, video_id))


@router.post(
    "/{id}/playback",
    response_model=Envelope[Playback],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="A short-lived signed HLS URL",
)
async def playback(
    principal: CurrentPrincipal, video_id: VideoId, limiter: Limiter, service: Service
) -> Envelope[Playback]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.playback(principal.user_id, video_id))


@router.put(
    "/{id}/progress",
    response_model=Envelope[VideoProgressView],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="Idempotent watch progress",
)
async def progress(
    principal: CurrentPrincipal,
    video_id: VideoId,
    body: ProgressRequest,
    key: Key,
    limiter: Limiter,
    service: Service,
) -> Envelope[VideoProgressView]:
    await limiter.check_progress_write(principal.user_id)
    return Envelope(data=await service.record_progress(principal.user_id, video_id, body, key))


@router.get(
    "/{id}/captions",
    response_model=Envelope[list[CaptionTrack]],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="Caption tracks, as short-lived signed URLs",
)
async def captions(
    principal: CurrentPrincipal, video_id: VideoId, limiter: Limiter, service: Service
) -> Envelope[list[CaptionTrack]]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.captions(principal.user_id, video_id))


@router.get(
    "/{id}/transcript",
    response_model=Envelope[TranscriptView],
    responses=error_responses(400, 401, 404, 409, 429, 503),
    summary="The timed transcript in the video's language",
)
async def transcript(
    principal: CurrentPrincipal, video_id: VideoId, limiter: Limiter, service: Service
) -> Envelope[TranscriptView]:
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.transcript(principal.user_id, video_id))
