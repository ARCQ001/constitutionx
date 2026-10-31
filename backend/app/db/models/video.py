"""§10.4 — Visual Learning video (4 tables).

The database holds metadata, storage keys and versions only: no ``BYTEA``, no
base64, no blob table (REQ-VID-002). Captions, transcripts and a user's watch
progress go with their video (``ON DELETE CASCADE``, as §10 annotates).

``supersedes_id`` / ``superseded_by_id`` are plain UUIDs, as §10 lists them
(P3-D10, C7). ``visual_module_id`` references a module, so it is ``RESTRICT``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import (
    CAPTION_FORMAT,
    PROCESSING_STATUS,
    VERIFICATION_STATUS,
    CaptionFormat,
    ProcessingStatus,
    VerificationStatus,
)
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.media import RenditionList, TranscriptSegments

_VIDEO_ID = "video.id"


class Video(Record, Base):
    __tablename__ = "video"

    title: Mapped[str | None]
    description: Mapped[str | None]
    topic: Mapped[str | None]
    storage_provider: Mapped[str]
    storage_key: Mapped[str]
    hls_manifest_key: Mapped[str]
    thumbnail_key: Mapped[str]
    duration_seconds: Mapped[int]
    renditions: Mapped[RenditionList] = mapped_column(ValidatedJSONB(RenditionList))
    aspect_ratio: Mapped[str | None]
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    checksum: Mapped[str | None]
    default_language: Mapped[str]
    has_captions: Mapped[bool] = mapped_column(server_default=false())
    version: Mapped[str]
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )
    processing_status: Mapped[ProcessingStatus] = mapped_column(PROCESSING_STATUS)
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None]
    superseded_by_id: Mapped[uuid.UUID | None]
    visual_module_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("visual_module.id", ondelete="RESTRICT")
    )

    __table_args__ = (
        CheckConstraint("duration_seconds > 0", name="duration_positive"),
        Index("ix_video_topic", "topic"),
        Index("ix_video_processing_status", "processing_status"),
        Index("ix_video_verification_status", "verification_status"),
    )


class VideoCaption(Record, Base):
    __tablename__ = "video_caption"

    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_VIDEO_ID, ondelete="CASCADE"))
    language: Mapped[str]
    format: Mapped[CaptionFormat] = mapped_column(CAPTION_FORMAT)
    storage_key: Mapped[str]
    is_auto_generated: Mapped[bool]
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)

    __table_args__ = (UniqueConstraint("video_id", "language", "format"),)


class VideoTranscript(Record, Base):
    __tablename__ = "video_transcript"

    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_VIDEO_ID, ondelete="CASCADE"))
    language: Mapped[str]
    storage_key: Mapped[str | None]
    segments: Mapped[TranscriptSegments] = mapped_column(ValidatedJSONB(TranscriptSegments))
    is_auto_generated: Mapped[bool | None]
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)

    __table_args__ = (UniqueConstraint("video_id", "language"),)


class VideoProgress(Record, Base):
    __tablename__ = "video_progress"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_VIDEO_ID, ondelete="CASCADE"))
    position_seconds: Mapped[int] = mapped_column(server_default=text("0"))
    watched_seconds: Mapped[int] = mapped_column(server_default=text("0"))
    max_position_seconds: Mapped[int] = mapped_column(server_default=text("0"))
    completed: Mapped[bool] = mapped_column(server_default=false())
    completed_at: Mapped[datetime | None]
    last_watched_at: Mapped[datetime | None]
    # Proposed migration 0012 (owner review pending): server-verifiable report ordering.
    # Deferred, so a database still at 0011 is never asked for them while the
    # VIDEO_PROGRESS_SESSIONS switch is off.
    last_session_at: Mapped[datetime | None] = mapped_column(deferred=True)
    last_report_seq: Mapped[int | None] = mapped_column(deferred=True)

    __table_args__ = (UniqueConstraint("user_id", "video_id"),)


# §10: INDEX (user_id, last_watched_at DESC)
Index(
    "ix_video_progress_user_id_last_watched_at",
    VideoProgress.user_id,
    VideoProgress.last_watched_at.desc(),
)
