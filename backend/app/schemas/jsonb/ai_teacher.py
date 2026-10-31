"""§11 JSONB contracts for the AI Teacher (spec v3.5, ADR 0016)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from app.schemas.jsonb.base import JsonbModel
from app.schemas.jsonb.citation import Citation


class ChunkIdList(JsonbModel):
    """``ai_message.retrieved_chunk_ids`` and ``ai_report.chunk_ids``."""

    chunk_ids: list[str]


class AnswerClaim(JsonbModel):
    text: str
    chunk_ids: list[str]


class DocumentCitation(JsonbModel):
    """§16.3 — a claim grounded in the user's own document; never authoritative."""

    citation_id: UUID
    source_kind: Literal["user_document"]
    document_id: UUID
    filename: str
    chunk_id: str
    page_from: int
    page_to: int


class AiAnswer(JsonbModel):
    """``ai_message.answer`` — the §15 answer exactly as it was served."""

    answer: str
    claims: list[AnswerClaim]
    citations: list[Citation]
    document_citations: list[DocumentCitation]
    confidence: Literal["high", "medium", "low"]
    follow_up_questions: list[str]
    language: Literal["en", "hi", "hinglish"]
