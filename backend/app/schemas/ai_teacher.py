"""AI Teacher request and response models — §9.7 (v3.5), §15, §16.3, REQ-PLAY-020; ADR 0016.

Every assistant message carries the AI notice (REQ-PLAY-020). Document citations are a
separate list from authoritative citations and are labelled as the user's own source.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.jsonb.ai_teacher import AiAnswer

AI_NOTICE = (
    "AI-generated from the sources shown. Educational explanation, not legal advice. "
    "Check the cited Articles."
)
DOCUMENT_LABEL = "Your document — not verified law"
SOURCE_UNAVAILABLE = (
    "A document this answer used has been deleted or has expired. "
    "Its citations are no longer available."
)


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=2000)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)


class MessageView(_Response):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    outcome: Literal["answered", "insufficient_evidence", "clarification", "failed"] | None
    answer: AiAnswer | None
    created_at: datetime
    notice: str | None
    document_label: str | None
    #: Cited documents since deleted or expired (REQ-AIT-002): the answer text is kept, but
    #: these sources are shown as no longer available, never as live links.
    unavailable_document_ids: list[uuid.UUID] = Field(default_factory=list)
    unavailable_note: str | None = None


class Reply(_Response):
    thread_id: uuid.UUID
    user_message: MessageView
    reply: MessageView


class ThreadItem(_Response):
    id: uuid.UUID
    title: str | None
    updated_at: datetime


class ThreadView(_Response):
    id: uuid.UUID
    title: str | None
    messages: list[MessageView]


class PageView(_Response):
    page_number: int
    text_status: Literal["text", "scanned", "empty", "ocr"]


class DocumentView(_Response):
    id: uuid.UUID
    filename: str
    byte_size: int
    status: Literal["uploaded", "processing", "ready", "failed"]
    failure_reason: str | None
    page_count: int | None
    text_pages: int | None
    scanned_pages: int | None
    ocr_pages: int | None
    retain_until: datetime
    created_at: datetime
    label: str = DOCUMENT_LABEL


class DocumentDetail(DocumentView):
    pages: list[PageView]


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class ReportView(_Response):
    id: uuid.UUID
    message_id: uuid.UUID
