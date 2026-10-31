"""§10.8 — AI Teacher (6 tables; spec v3.5, migration 0010, ADR 0016).

Every row is the user's data (REQ-AIT-001): it cascades from ``user`` and is read only by its
owner. A user document's bytes are never stored here (REQ-AIT-002, REQ-VID-002): they are
staged in Redis for the worker and deleted once processed.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import pg_enum
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.ai_teacher import AiAnswer, ChunkIdList

_USER = "user.id"


class AiMessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class AiMessageOutcome(StrEnum):
    ANSWERED = "answered"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CLARIFICATION = "clarification"
    FAILED = "failed"


class UserDocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class PageTextStatus(StrEnum):
    TEXT = "text"
    SCANNED = "scanned"  # an image page that was not read
    EMPTY = "empty"
    OCR = "ocr"  # an image page read by local OCR (C4, option O2)


AI_MESSAGE_ROLE = pg_enum(AiMessageRole, "ai_message_role")
AI_MESSAGE_OUTCOME = pg_enum(AiMessageOutcome, "ai_message_outcome")
USER_DOCUMENT_STATUS = pg_enum(UserDocumentStatus, "user_document_status")
PAGE_TEXT_STATUS = pg_enum(PageTextStatus, "page_text_status")


class AiThread(Record, Base):
    __tablename__ = "ai_thread"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER, ondelete="CASCADE"), index=True)
    title: Mapped[str | None]


class AiMessage(Record, Base):
    __tablename__ = "ai_message"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_thread.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER, ondelete="CASCADE"))
    role: Mapped[AiMessageRole] = mapped_column(AI_MESSAGE_ROLE)
    content: Mapped[str]
    outcome: Mapped[AiMessageOutcome | None] = mapped_column(AI_MESSAGE_OUTCOME)
    answer: Mapped[AiAnswer | None] = mapped_column(ValidatedJSONB(AiAnswer))
    prompt_version: Mapped[str | None]
    model: Mapped[str | None]
    request_id: Mapped[str | None]
    retrieved_chunk_ids: Mapped[ChunkIdList | None] = mapped_column(ValidatedJSONB(ChunkIdList))
    tokens_in: Mapped[int | None]
    tokens_out: Mapped[int | None]
    latency_ms: Mapped[int | None]


class UserDocument(Record, Base):
    __tablename__ = "user_document"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER, ondelete="CASCADE"), index=True)
    filename: Mapped[str]
    sha256: Mapped[str]
    byte_size: Mapped[int]
    page_count: Mapped[int | None]
    status: Mapped[UserDocumentStatus] = mapped_column(USER_DOCUMENT_STATUS)
    failure_reason: Mapped[str | None]
    text_pages: Mapped[int | None]
    scanned_pages: Mapped[int | None]
    ocr_pages: Mapped[int | None]
    chunk_count: Mapped[int | None]
    retain_until: Mapped[datetime]

    __table_args__ = (
        UniqueConstraint("user_id", "sha256"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),
    )


class UserDocumentPage(Record, Base):
    __tablename__ = "user_document_page"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_document.id", ondelete="CASCADE")
    )
    page_number: Mapped[int]
    text_status: Mapped[PageTextStatus] = mapped_column(PAGE_TEXT_STATUS)
    char_count: Mapped[int]

    __table_args__ = (UniqueConstraint("document_id", "page_number"),)


class UserDocumentChunk(Record, Base):
    __tablename__ = "user_document_chunk"

    chunk_id: Mapped[str] = mapped_column(unique=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_document.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER, ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int]
    page_from: Mapped[int]
    page_to: Mapped[int]
    text: Mapped[str]
    token_count: Mapped[int]


class AiReport(Record, Base):
    """REQ-PLAY-018/019: a user's report of an AI answer, with what is needed to diagnose it."""

    __tablename__ = "ai_report"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER, ondelete="CASCADE"))
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_message.id", ondelete="CASCADE"))
    reason: Mapped[str]
    request_id: Mapped[str | None]
    prompt_version: Mapped[str | None]
    chunk_ids: Mapped[ChunkIdList | None] = mapped_column(ValidatedJSONB(ChunkIdList))
