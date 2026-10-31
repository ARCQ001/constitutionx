"""Video request and response models — §9.7 (``/videos``), §20.1, §21; REQ-VID-011–015.

Metadata and short-lived signed URLs only: no bytes, no storage keys, no signing key
(REQ-VID-031, REQ-VID-035).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

FIXTURE_LABEL = "Synthetic test video — not educational content"


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class VideoProgressView(_Response):
    position_seconds: int
    watched_seconds: int
    max_position_seconds: int
    completed: bool


class VideoItem(_Response):
    id: uuid.UUID
    title: str | None
    description: str | None
    topic: str | None
    duration_seconds: int
    has_captions: bool
    renditions: list[str]
    #: Signed poster URL (REQ-VID-038); None when media delivery is not configured.
    thumbnail_url: str | None
    progress: VideoProgressView | None
    #: Set only on a development synthetic fixture.
    label: str | None


class Playback(_Response):
    manifest_url: str
    expires_at: datetime
    resume_position_seconds: int
    #: REQ-VID-012: offer "Resume / Start over" when the saved position is past 30 s.
    offer_resume: bool
    #: Server-signed session for ordering progress reports (proposed migration 0012); None
    #: while VIDEO_PROGRESS_SESSIONS is off.
    playback_session: str | None = None


class ProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position_seconds: int = Field(ge=0, le=86_400)
    #: Seconds actually played since the previous report (REQ-VID-013: at most every 10 s,
    #: plus pause/seek/background/dispose); capped server-side by elapsed time.
    watched_delta_seconds: int = Field(ge=0, le=60)
    #: When the client created this report (UTC); orders reports so stale ones never apply.
    sent_at: AwareDatetime
    #: With VIDEO_PROGRESS_SESSIONS: the token from ``POST /playback`` and this report's
    #: sequence number within that session (1, 2, 3, ...).
    playback_session: str | None = Field(default=None, max_length=512)
    seq: int | None = Field(default=None, ge=1, le=1_000_000)


class CaptionTrack(_Response):
    language: str
    format: str
    #: Signed, short-lived URL of the caption file (REQ-VID-033); never cached by the client.
    url: str
    expires_at: datetime
    auto_generated: bool


class TranscriptSegmentView(_Response):
    index: int
    start_seconds: float
    end_seconds: float
    text: str


class TranscriptView(_Response):
    language: str
    auto_generated: bool | None
    segments: list[TranscriptSegmentView]
