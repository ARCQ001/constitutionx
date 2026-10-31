"""A user's AI Teacher data at account level: purge and export — REQ-ACC-004/008 (v3.5, C9).

Called by the account purge job and the export endpoint (both still to be built, ADR 0010 C1);
they live here so that neither can forget the vector store.

**Purge** deletes vectors before rows: every document goes as in ``delete_document`` (by
chunk id, then by ``document_id``), then one ``user_id`` filtered delete catches vectors of a
run that crashed before its rows were written. If the store cannot be reached, nothing is
deleted and ``AiError`` propagates: the account's rows (and its pending-deletion state) remain,
so the next purge run retries. Rows are never removed while vectors may still be retrievable.

**Export** returns the user's threads with their messages, document metadata and — owner
decision 2026-10-19 — each retained document's extracted text with page references, OCR-derived
text marked. Never PDF bytes, chunk ids, vector data, or anything of another user.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import AiUnavailable
from app.ai.retrieval import VectorStore
from app.core.config import Settings
from app.db.models.ai_teacher import (
    AiMessage,
    AiThread,
    PageTextStatus,
    UserDocument,
    UserDocumentChunk,
    UserDocumentPage,
)
from app.repositories.ai_teacher_repo import AiTeacherRepository
from app.services.user_document_service import delete_document
from app.workers.queue import JobQueue


async def purge_ai_data(
    session: AsyncSession,
    store: VectorStore | None,
    queue: JobQueue,
    settings: Settings,
    user_id: uuid.UUID,
) -> None:
    """Vectors, staged bytes, then rows; the caller commits. Raises ``AiError`` to retry."""
    repo = AiTeacherRepository(session)
    documents = list(await repo.documents(user_id))
    if store is None:
        if any([await repo.chunk_ids(d.id) for d in documents]):
            raise AiUnavailable("vectors exist and the store is not configured")
    else:
        for document in documents:
            await delete_document(repo, store, settings, document)
        await store.delete_where(
            {"user_id": {"$eq": str(user_id)}}, namespace=settings.vector_user_collection
        )
    for document in documents:
        if store is None:
            await repo.delete_document(document)
        await queue.discard_upload(str(document.id))
    await session.execute(delete(AiThread).where(AiThread.user_id == user_id))


async def export_ai_data(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    now = datetime.now(UTC)
    threads = (
        (
            await session.execute(
                select(AiThread).where(AiThread.user_id == user_id).order_by(AiThread.created_at)
            )
        )
        .scalars()
        .all()
    )
    messages = (
        (
            await session.execute(
                select(AiMessage)
                .where(AiMessage.user_id == user_id)
                .order_by(AiMessage.created_at, AiMessage.role)
            )
        )
        .scalars()
        .all()
    )
    documents = (
        (
            await session.execute(
                select(UserDocument)
                .where(UserDocument.user_id == user_id)
                .order_by(UserDocument.created_at)
            )
        )
        .scalars()
        .all()
    )
    by_thread: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for m in messages:
        by_thread.setdefault(m.thread_id, []).append(
            {
                "role": m.role.value,
                "content": m.content,
                "outcome": m.outcome.value if m.outcome else None,
                "answer": m.answer.answer if m.answer else None,  # text only: no chunk ids
                "created_at": m.created_at.isoformat(),
            }
        )
    return {
        "threads": [
            {
                "title": t.title,
                "created_at": t.created_at.isoformat(),
                "messages": by_thread.get(t.id, []),
            }
            for t in threads
        ],
        "documents": [await _document(session, d, now) for d in documents],
    }


async def _document(session: AsyncSession, d: UserDocument, now: datetime) -> dict[str, Any]:
    """Metadata, and — while retained — the user's own extracted text with page references,
    OCR-derived text marked (owner decision 2026-10-19). Deleted documents have no rows; an
    expired one (past ``retain_until``) exports metadata only, as its text is due for deletion."""
    entry: dict[str, Any] = {
        "filename": d.filename,
        "byte_size": d.byte_size,
        "page_count": d.page_count,
        "status": d.status.value,
        "created_at": d.created_at.isoformat(),
        "retain_until": d.retain_until.isoformat(),
        "pages": [],
        "extracted_text": [],
    }
    if d.retain_until <= now:
        entry["extracted_text_note"] = "expired: extracted text is no longer retained"
        return entry
    pages = (
        (
            await session.execute(
                select(UserDocumentPage)
                .where(UserDocumentPage.document_id == d.id)
                .order_by(UserDocumentPage.page_number)
            )
        )
        .scalars()
        .all()
    )
    ocr = {p.page_number for p in pages if p.text_status == PageTextStatus.OCR}
    entry["pages"] = [
        {"page_number": p.page_number, "text_status": p.text_status.value} for p in pages
    ]
    chunks = (
        (
            await session.execute(
                select(UserDocumentChunk)
                .where(UserDocumentChunk.document_id == d.id)
                .order_by(UserDocumentChunk.chunk_index)
            )
        )
        .scalars()
        .all()
    )
    entry["extracted_text"] = [
        {
            "page_from": c.page_from,
            "page_to": c.page_to,
            "source": "ocr"
            if any(n in ocr for n in range(c.page_from, c.page_to + 1))
            else "text_layer",
            "text": c.text,
        }
        for c in chunks
    ]
    return entry
