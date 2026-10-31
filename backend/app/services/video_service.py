"""Video learning — §20.1, §21; REQ-VID-004, REQ-VID-012–015, REQ-VID-031–035.

**Servable** (REQ-VID-004): ``processing_status = ready`` and ``verification_status =
verified``. In development only, with ``MEDIA_DEV_FIXTURES_ENABLED``, a video whose topic is
``synthetic-fixture`` is also servable, labelled as test media; it is never educational content
and the switch is refused outside development (config validator).

**Playback** issues a signed CDN URL for the HLS master playlist (Bunny directory token: one
token covers every rendition and segment, ``app/media/signing.py``), valid at most 15 minutes.
FastAPI never touches video bytes (REQ-VID-031).

**Progress** (REQ-VID-013–015): the position is the latest report; ``max_position_seconds``
never moves backwards; ``watched_seconds`` grows by the reported play time, capped by the wall
time since the previous report (so a client cannot inflate it), and by the duration;
``completed`` is ``watched_seconds ≥ 90 %`` of the duration — seeking to the end never
completes a video. Reports are ordered by the client's ``sent_at``: a report not newer than
the last applied one changes nothing, so retries and late replays are harmless without any
cache or migration.
No XP is awarded for a video: REQ-XP-010 decides no video value yet.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, and_, exists, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.db.models.enums import ProcessingStatus, VerificationStatus
from app.db.models.video import Video, VideoCaption, VideoProgress, VideoTranscript
from app.media import playback_session
from app.media.signing import signed_playlist_url
from app.schemas.envelope import ErrorDetail
from app.schemas.video import (
    FIXTURE_LABEL,
    CaptionTrack,
    Playback,
    ProgressRequest,
    TranscriptSegmentView,
    TranscriptView,
    VideoItem,
    VideoProgressView,
)

FIXTURE_TOPIC = "synthetic-fixture"
RESUME_AFTER_SECONDS = 30
COMPLETE_SHARE = 0.9
SLACK_SECONDS = 3
STALE_AFTER = timedelta(hours=24)


def _progress_view(row: VideoProgress | None) -> VideoProgressView | None:
    if row is None:
        return None
    return VideoProgressView(
        position_seconds=row.position_seconds,
        watched_seconds=row.watched_seconds,
        max_position_seconds=row.max_position_seconds,
        completed=row.completed,
    )


class VideoService:
    def __init__(self, session: AsyncSession, settings: Settings, redis: RedisClient) -> None:
        self._session = session
        self._settings = settings
        self._redis = redis

    def _servable(self) -> ColumnElement[bool]:
        """Ready, and published: verified **with** a verified caption track and a verified
        transcript in its default language (REQ-VID-003/004) — or, in development with the
        switch on, the labelled synthetic fixture."""
        caption = exists().where(
            VideoCaption.video_id == Video.id,
            VideoCaption.language == Video.default_language,
            VideoCaption.verification_status == VerificationStatus.VERIFIED,
        )
        transcript = exists().where(
            VideoTranscript.video_id == Video.id,
            VideoTranscript.language == Video.default_language,
            VideoTranscript.verification_status == VerificationStatus.VERIFIED,
        )
        published = and_(
            Video.verification_status == VerificationStatus.VERIFIED, caption, transcript
        )
        if self._settings.media_dev_fixtures_enabled:
            published = or_(published, Video.topic == FIXTURE_TOPIC)
        return and_(Video.processing_status == ProcessingStatus.READY, published)

    def _track_ok(self, video: Video, status: ColumnElement[bool]) -> ColumnElement[bool]:
        """Verified tracks only; a development fixture's draft tracks are its own test media."""
        if self._settings.media_dev_fixtures_enabled and video.topic == FIXTURE_TOPIC:
            return true()
        return status

    def _sign(self, key: str) -> tuple[str, int] | None:
        s = self._settings
        if not (s.media_cdn_base_url and s.media_signing_key and s.media_signed_url_ttl_seconds):
            return None
        return signed_playlist_url(
            s.media_cdn_base_url,
            s.media_signing_key.get_secret_value(),
            "/" + key,
            ttl_seconds=s.media_signed_url_ttl_seconds,
        )

    def _item(self, video: Video, progress: VideoProgress | None) -> VideoItem:
        thumb = self._sign(video.thumbnail_key)
        return VideoItem(
            id=video.id,
            title=video.title,
            description=video.description,
            topic=video.topic,
            duration_seconds=video.duration_seconds,
            has_captions=video.has_captions,
            renditions=[r.label for r in video.renditions.renditions],
            thumbnail_url=thumb[0] if thumb else None,
            progress=_progress_view(progress),
            label=FIXTURE_LABEL if video.topic == FIXTURE_TOPIC else None,
        )

    async def _video(self, user_id: uuid.UUID, video_id: uuid.UUID) -> Video:
        """A servable video; otherwise 409 ``MEDIA_NOT_READY`` for a caller allowed to see this
        video's processing/review state — today its recorded reviewer (no admin role exists) —
        and 404 for everyone else and for unknown ids, so drafts are never revealed (owner
        decision 2026-10-19)."""
        video = await self._session.scalar(
            select(Video).where(Video.id == video_id, self._servable())
        )
        if video is not None:
            return video
        reviewer = await self._session.scalar(select(Video.reviewer_id).where(Video.id == video_id))
        if reviewer is not None and reviewer == user_id:
            raise AppError(ErrorCode.MEDIA_NOT_READY)
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND)

    async def _progress(
        self,
        user_id: uuid.UUID,
        video_id: uuid.UUID,
        *,
        lock: bool = False,
        ordering: bool = False,
    ) -> VideoProgress | None:
        statement = select(VideoProgress).where(
            VideoProgress.user_id == user_id, VideoProgress.video_id == video_id
        )
        if ordering:  # the migration-0012 columns, read only when the switch is on
            statement = statement.options(
                undefer(VideoProgress.last_session_at), undefer(VideoProgress.last_report_seq)
            )
        if lock:
            statement = statement.with_for_update()
        result: VideoProgress | None = await self._session.scalar(statement)
        return result

    async def videos(self, user_id: uuid.UUID) -> list[VideoItem]:
        statement = select(Video).where(self._servable()).order_by(Video.title)
        videos = (await self._session.execute(statement)).scalars().all()
        rows = (
            (
                await self._session.execute(
                    select(VideoProgress).where(
                        VideoProgress.user_id == user_id,
                        VideoProgress.video_id.in_([v.id for v in videos]),
                    )
                )
            )
            .scalars()
            .all()
        )
        by_video = {r.video_id: r for r in rows}
        return [self._item(v, by_video.get(v.id)) for v in videos]

    async def get(self, user_id: uuid.UUID, video_id: uuid.UUID) -> VideoItem:
        video = await self._video(user_id, video_id)
        return self._item(video, await self._progress(user_id, video.id))

    async def playback(self, user_id: uuid.UUID, video_id: uuid.UUID) -> Playback:
        video = await self._video(user_id, video_id)
        signed = self._sign(video.hls_manifest_key)
        if signed is None:
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)  # media delivery not configured
        url, expires = signed
        progress = await self._progress(user_id, video.id)
        position = progress.position_seconds if progress and not progress.completed else 0
        token = (
            playback_session.issue(
                self._settings.jwt_secret.get_secret_value(),
                user_id,
                video.id,
                datetime.now(UTC),
            )
            if self._settings.video_progress_sessions
            else None
        )
        return Playback(
            manifest_url=url,
            expires_at=datetime.fromtimestamp(expires, UTC),
            resume_position_seconds=position,
            offer_resume=position > RESUME_AFTER_SECONDS,
            playback_session=token,
        )

    async def captions(self, user_id: uuid.UUID, video_id: uuid.UUID) -> list[CaptionTrack]:
        video = await self._video(user_id, video_id)
        rows = (
            (
                await self._session.execute(
                    select(VideoCaption)
                    .where(
                        VideoCaption.video_id == video.id,
                        self._track_ok(
                            video,
                            VideoCaption.verification_status == VerificationStatus.VERIFIED,
                        ),
                    )
                    .order_by(VideoCaption.language)
                )
            )
            .scalars()
            .all()
        )
        tracks = []
        for row in rows:
            signed = self._sign(row.storage_key)
            if signed is None:
                raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)  # media delivery not configured
            tracks.append(
                CaptionTrack(
                    language=row.language,
                    format=row.format.value,
                    url=signed[0],
                    expires_at=datetime.fromtimestamp(signed[1], UTC),
                    auto_generated=row.is_auto_generated,
                )
            )
        return tracks

    async def transcript(self, user_id: uuid.UUID, video_id: uuid.UUID) -> TranscriptView:
        video = await self._video(user_id, video_id)
        row = await self._session.scalar(
            select(VideoTranscript).where(
                VideoTranscript.video_id == video.id,
                VideoTranscript.language == video.default_language,
                self._track_ok(
                    video, VideoTranscript.verification_status == VerificationStatus.VERIFIED
                ),
            )
        )
        if row is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return TranscriptView(
            language=row.language,
            auto_generated=row.is_auto_generated,
            segments=[
                TranscriptSegmentView(
                    index=seg.index,
                    start_seconds=seg.start_seconds,
                    end_seconds=seg.end_seconds,
                    text=seg.text,
                )
                for seg in row.segments.segments
            ],
        )

    async def _record_in_session(
        self, user_id: uuid.UUID, video: Video, request: ProgressRequest, now: datetime
    ) -> VideoProgressView:
        """Order by the server-signed ``(session issued at, seq)``; nothing from the client
        clock. Equal or older pairs — retries, replays after any cache expiry, reports from an
        older session — change nothing. Watched time is capped by server time between applied
        reports; a newer report always sets the position (backward seeks included) while
        ``max_position_seconds`` only grows."""
        if request.playback_session is None or request.seq is None:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                details=[ErrorDetail(field="playback_session", issue="is required")],
            )
        try:
            session = playback_session.verify(
                self._settings.jwt_secret.get_secret_value(),
                request.playback_session,
                user_id,
                video.id,
                now,
            )
        except playback_session.InvalidSession:
            raise AppError(
                ErrorCode.VALIDATION_FAILED,
                details=[ErrorDetail(field="playback_session", issue="is invalid or expired")],
            ) from None
        row = await self._progress(user_id, video.id, lock=True, ordering=True)
        order = (session.issued_at, request.seq)
        stored = (
            (row.last_session_at, row.last_report_seq or 0)
            if row is not None and row.last_session_at is not None
            else None
        )
        if row is not None and stored is not None and order <= stored:
            view = _progress_view(row)
            assert view is not None
            return view  # a retry, a late replay or an older session: nothing applied
        if row is None:
            row = VideoProgress(
                user_id=user_id,
                video_id=video.id,
                position_seconds=0,
                watched_seconds=0,
                max_position_seconds=0,
                completed=False,
            )
            self._session.add(row)
            elapsed = request.watched_delta_seconds
        else:
            last = row.last_watched_at or now
            elapsed = math.ceil((now - last).total_seconds()) + SLACK_SECONDS
        position = min(request.position_seconds, video.duration_seconds)
        row.position_seconds = position
        row.max_position_seconds = max(row.max_position_seconds, position)
        delta = min(request.watched_delta_seconds, max(elapsed, 0))
        row.watched_seconds = min(row.watched_seconds + delta, video.duration_seconds)
        row.last_watched_at = now  # server time
        row.last_session_at, row.last_report_seq = order
        if not row.completed and row.watched_seconds >= COMPLETE_SHARE * video.duration_seconds:
            row.completed = True
            row.completed_at = now
        await self._session.commit()
        view = _progress_view(row)
        assert view is not None
        return view

    async def record_progress(
        self, user_id: uuid.UUID, video_id: uuid.UUID, request: ProgressRequest, key: str
    ) -> VideoProgressView:
        """Apply one report, ordered by its ``sent_at`` (stored in ``last_watched_at``).

        The client clock is not trusted on its own: the app stamps reports with server-corrected
        time (from the HTTP ``Date`` header), and the server bounds it here. A ``sent_at`` in the
        future is clamped to now (a fast clock never loses progress, and nothing later than now
        is ever stored). A report not newer than the last one applied — an exact retry, a replay
        after any cache window, an older report overtaken by a newer one, or an equal timestamp
        — changes nothing and returns the current state; so does one older than
        ``STALE_AFTER``. A newer report always applies, including a legitimate backward seek
        (the position moves back; ``max_position_seconds`` never does). ``key`` is the
        REQ-VID-014 Idempotency-Key; ordering, not a cache, makes the write idempotent.
        """
        del key
        video = await self._video(user_id, video_id)
        now = datetime.now(UTC)
        if self._settings.video_progress_sessions:
            return await self._record_in_session(user_id, video, request, now)
        sent = min(request.sent_at.astimezone(UTC), now)
        row = await self._progress(user_id, video.id, lock=True)
        stale = sent < now - STALE_AFTER or (
            row is not None and row.last_watched_at is not None and sent <= row.last_watched_at
        )
        if stale:
            return _progress_view(row) or VideoProgressView(
                position_seconds=0, watched_seconds=0, max_position_seconds=0, completed=False
            )
        position = min(request.position_seconds, video.duration_seconds)
        if row is None:
            row = VideoProgress(
                user_id=user_id,
                video_id=video.id,
                position_seconds=0,
                watched_seconds=0,
                max_position_seconds=0,
                completed=False,
            )
            self._session.add(row)
            elapsed = request.watched_delta_seconds  # first report: nothing to compare with
        else:
            last = row.last_watched_at or sent
            elapsed = math.ceil((sent - last).total_seconds()) + SLACK_SECONDS
        delta = min(request.watched_delta_seconds, max(elapsed, 0))
        row.position_seconds = position
        row.max_position_seconds = max(row.max_position_seconds, position)
        row.watched_seconds = min(row.watched_seconds + delta, video.duration_seconds)
        row.last_watched_at = sent
        if not row.completed and row.watched_seconds >= COMPLETE_SHARE * video.duration_seconds:
            row.completed = True
            row.completed_at = now
        await self._session.commit()
        view = _progress_view(row)
        assert view is not None
        return view
