"""§10.8 — AI Teacher (spec v3.5, ADR 0016), transcribed from the specification."""

from __future__ import annotations

from tests.schema_spec.spec import Table, jsonb, opt, ref, req

TABLES: dict[str, Table] = {
    "ai_thread": Table(
        columns={"user_id": ref("user", "CASCADE"), "title": opt("text")},
        indexes={"ix_ai_thread_user_id": ("user_id",)},
    ),
    "ai_message": Table(
        columns={
            "thread_id": ref("ai_thread", "CASCADE"),
            "user_id": ref("user", "CASCADE"),
            "role": req("ai_message_role"),
            "content": req("text"),
            "outcome": opt("ai_message_outcome"),
            "answer": jsonb("AiAnswer"),
            "prompt_version": opt("text"),
            "model": opt("text"),
            "request_id": opt("text"),
            "retrieved_chunk_ids": jsonb("ChunkIdList"),
            "tokens_in": opt("int4"),
            "tokens_out": opt("int4"),
            "latency_ms": opt("int4"),
        },
        indexes={"ix_ai_message_thread_id": ("thread_id",)},
    ),
    "user_document": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "filename": req("text"),
            "sha256": req("text"),
            "byte_size": req("int4"),
            "page_count": opt("int4"),
            "status": req("user_document_status"),
            "failure_reason": opt("text"),
            "text_pages": opt("int4"),
            "scanned_pages": opt("int4"),
            "ocr_pages": opt("int4"),
            "chunk_count": opt("int4"),
            "retain_until": req("timestamptz"),
        },
        unique=(("user_id", "sha256"),),
        checks=("sha256 ~ '^[0-9a-f]{64}$'",),
        indexes={"ix_user_document_user_id": ("user_id",)},
    ),
    "user_document_page": Table(
        columns={
            "document_id": ref("user_document", "CASCADE"),
            "page_number": req("int4"),
            "text_status": req("page_text_status"),
            "char_count": req("int4"),
        },
        unique=(("document_id", "page_number"),),
    ),
    "user_document_chunk": Table(
        columns={
            "chunk_id": req("text"),
            "document_id": ref("user_document", "CASCADE"),
            "user_id": ref("user", "CASCADE"),
            "chunk_index": req("int4"),
            "page_from": req("int4"),
            "page_to": req("int4"),
            "text": req("text"),
            "token_count": req("int4"),
        },
        unique=(("chunk_id",),),
        indexes={
            "ix_user_document_chunk_document_id": ("document_id",),
            "ix_user_document_chunk_user_id": ("user_id",),
        },
    ),
    "ai_report": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "message_id": ref("ai_message", "CASCADE"),
            "reason": req("text"),
            "request_id": opt("text"),
            "prompt_version": opt("text"),
            "chunk_ids": jsonb("ChunkIdList"),
        },
    ),
}
