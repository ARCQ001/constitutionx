"""User documents: processing, deletion and retention — REQ-ING-009, REQ-AIT-001–004; ADR 0016.

**Processing** (worker only): the staged bytes are taken once from Redis; the document is
validated and read page by page (``pdf``), chunked within page metadata (``chunks``),
embedded and upserted to the user-document namespace with the owner on every vector, then
its pages and chunks are written and it becomes ``ready``. Any failure ends ``failed`` with a
fixed reason, and vectors already upserted for it are removed. If the document was deleted
while it was being processed, the worker removes the vectors it wrote and stops.

**Deletion** (API, retention sweep, account purge): vectors first, then rows. If the vector
store cannot be reached nothing is deleted and the caller gets 503, so a document is never
left with orphaned vectors that could still be retrieved.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import AiError, AiProvider
from app.ai.quota import DailyQuota
from app.ai.retrieval import Vector, VectorStore
from app.core.config import Settings
from app.core.redis import RedisClient
from app.db.models.ai_teacher import (
    PageTextStatus,
    UserDocument,
    UserDocumentChunk,
    UserDocumentPage,
    UserDocumentStatus,
)
from app.repositories.ai_teacher_repo import AiTeacherRepository
from app.workers.lease import Lease, claim, heartbeat, reclaim_stuck
from app.workers.queue import JobQueue
from app.workers.user_documents.chunks import DocChunk, chunk_pages
from app.workers.user_documents.ocr import find_ocr
from app.workers.user_documents.pdf import REASONS, DocumentRejected, Page, read_pages

_log = logging.getLogger("app.user_documents")
EMBED_BATCH = 50
#: A document still ``uploaded`` this long after its last update lost its queue job.
ORPHAN_AFTER = timedelta(minutes=2)
#: Periodic recovery treats ``processing`` as stuck only after this long untouched.
STUCK_AFTER = timedelta(minutes=15)

Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]


async def delete_document(
    repo: AiTeacherRepository, store: VectorStore, settings: Settings, document: UserDocument
) -> None:
    """Vectors, then rows (the caller commits). Raises ``AiError`` if vectors can't go.

    Vectors go by id (the chunks the database knows) and then by ``document_id`` filter, which
    also removes vectors a crashed run wrote before its chunks reached the database.
    """
    namespace = settings.vector_user_collection
    await store.delete(await repo.chunk_ids(document.id), namespace=namespace)
    await store.delete_where({"document_id": {"$eq": str(document.id)}}, namespace=namespace)
    await repo.delete_document(document)


def _vectors(
    document: UserDocument, chunks: list[DocChunk], values: list[list[float]]
) -> list[Vector]:
    return [
        Vector(
            c.chunk_id,
            v,
            {
                "user_id": str(document.user_id),
                "document_id": str(document.id),
                "page_from": c.page_from,
                "page_to": c.page_to,
                "source_kind": "user_document",
            },
        )
        for c, v in zip(chunks, values, strict=True)
    ]


def _still_ours(document: UserDocument, lease: Lease) -> bool:
    return document.status == UserDocumentStatus.PROCESSING and document.updated_at == lease.stamp


class DocumentProcessor:
    """The worker's side: one job processes one document."""

    def __init__(
        self,
        sessions: Sessions,
        queue: JobQueue,
        redis: RedisClient,
        provider: AiProvider,
        store: VectorStore,
        settings: Settings,
    ) -> None:
        self._sessions = sessions
        self._queue = queue
        self._redis = redis
        self._provider = provider
        self._store = store
        self._settings = settings
        # Local OCR for image pages when Tesseract and Poppler are installed (C4, option O2).
        self._ocr = find_ocr()

    async def process(self, document_id: uuid.UUID) -> UserDocumentStatus | None:
        """Claim the document (atomic), work under a heartbeat, write the result only while the
        lease is still held. Returns None when the document was not claimable or the lease
        was lost to recovery (another worker then owns it)."""
        # Read, not taken: the bytes stay staged until processing ends, so a worker restart
        # mid-run can process the document again (``recover``); a finished run removes them.
        content = await self._queue.peek_upload(str(document_id))
        lease = await claim(
            self._sessions,
            UserDocument,
            UserDocument.status,
            document_id,
            from_status=UserDocumentStatus.UPLOADED,
            to_status=UserDocumentStatus.PROCESSING,
        )
        if lease is None:
            return None
        async with heartbeat(lease):
            outcome = await self._work(document_id, content, lease)
        del content
        if lease.gone():
            return None  # reclaimed: the new owner rewrites the same deterministic vectors
        if isinstance(outcome, str):
            return await self._fail(document_id, outcome, lease)
        return await self._finish(document_id, outcome, lease)

    async def _work(
        self, document_id: uuid.UUID, content: bytes | None, lease: Lease
    ) -> str | tuple[list[Page], list[DocChunk], list[str]]:
        """Extraction, OCR and embedding. Returns a failure reason or what to write."""
        if content is None:
            return "expired"
        try:
            pages = await asyncio.to_thread(
                read_pages,
                content,
                max_bytes=self._settings.document_max_bytes,
                max_pages=self._settings.document_max_pages,
                ocr=self._ocr,
            )
        except DocumentRejected as rejected:
            return rejected.reason
        if lease.gone():
            return "unavailable"
        try:
            await DailyQuota(self._redis, self._settings).consume("document_pages", len(pages))
        except AiError:
            return "unavailable"
        chunks = chunk_pages(str(document_id), pages)
        written: list[str] = []
        try:
            async with self._sessions() as session:
                owner = await AiTeacherRepository(session).document_by_id(document_id)
                assert owner is not None
            for start in range(0, len(chunks), EMBED_BATCH):
                if lease.gone():
                    return "unavailable"
                batch = chunks[start : start + EMBED_BATCH]
                # No filename leaves the backend: the embedding title is "none" (ADR 0016).
                values, _ = await self._provider.embed([c.text for c in batch], kind="document")
                await self._store.upsert(
                    _vectors(owner, batch, values), namespace=self._settings.vector_user_collection
                )
                written += [c.chunk_id for c in batch]
        except AiError:
            if not lease.gone():
                await self._remove(written)
            return "unavailable"
        return pages, chunks, written

    async def _finish(
        self,
        document_id: uuid.UUID,
        result: tuple[list[Page], list[DocChunk], list[str]],
        lease: Lease,
    ) -> UserDocumentStatus | None:
        pages, chunks, written = result
        async with self._sessions() as session, session.begin():
            repo = AiTeacherRepository(session)
            document = await repo.document_by_id(document_id)
            if document is None:  # deleted while processing: take our vectors back
                await self._remove(written)
                return None
            if not _still_ours(document, lease):
                return None  # lease lost at the last moment: the new owner finishes
            for page in pages:
                session.add(
                    UserDocumentPage(
                        document_id=document.id,
                        page_number=page.number,
                        text_status=PageTextStatus(page.status),
                        char_count=len(page.text),
                    )
                )
            for chunk in chunks:
                session.add(
                    UserDocumentChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=document.id,
                        user_id=document.user_id,
                        chunk_index=chunk.chunk_index,
                        page_from=chunk.page_from,
                        page_to=chunk.page_to,
                        text=chunk.text,
                        token_count=chunk.token_count,
                    )
                )
            document.status = UserDocumentStatus.READY
            document.page_count = len(pages)
            document.text_pages = sum(p.status == "text" for p in pages)
            document.scanned_pages = sum(p.status == "scanned" for p in pages)
            document.ocr_pages = sum(p.status == "ocr" for p in pages)
            document.chunk_count = len(chunks)
        await self._queue.discard_upload(str(document_id))  # REQ-AIT-002: bytes gone
        return UserDocumentStatus.READY

    async def _remove(self, chunk_ids: list[str]) -> None:
        try:
            await self._store.delete(chunk_ids, namespace=self._settings.vector_user_collection)
        except AiError:
            _log.error("user_document_vector_cleanup_failed", extra={"count": len(chunk_ids)})

    async def _fail(
        self, document_id: uuid.UUID, reason: str, lease: Lease | None = None
    ) -> UserDocumentStatus | None:
        async with self._sessions() as session, session.begin():
            document = await AiTeacherRepository(session).document_by_id(document_id)
            if document is None:
                return None
            if lease is not None and not _still_ours(document, lease):
                return None  # no longer ours
            document.status = UserDocumentStatus.FAILED
            document.failure_reason = REASONS[reason]
        await self._queue.discard_upload(str(document_id))  # REQ-AIT-002: bytes gone
        return UserDocumentStatus.FAILED

    async def recover(
        self, stuck_after: timedelta = timedelta(0), now: datetime | None = None
    ) -> tuple[int, int]:
        """Requeue interrupted work; never lose it, never run it twice.

        Documents left ``processing`` (not updated for ``stuck_after``; at worker start that is
        all of them) are requeued when their bytes are still staged, else marked failed
        ("upload again"); vectors a crashed run wrote are removed first (chunk ids are
        deterministic, so a rerun rewrites the same vectors). Documents still ``uploaded``
        after ``ORPHAN_AFTER`` lost their job and are queued again. A duplicate job is
        harmless: processing starts only from ``uploaded``, under a row lock. Runs at start
        and periodically (the worker's sweep). Returns (requeued, failed)."""
        requeued = failed = 0
        now = now or datetime.now(UTC)
        # Atomic: only rows with no heartbeat since the cutoff, each claimed by one recoverer.
        ids = await reclaim_stuck(
            self._sessions,
            UserDocument,
            UserDocument.status,
            processing=UserDocumentStatus.PROCESSING,
            back_to=UserDocumentStatus.UPLOADED,
            cutoff=now - stuck_after,
        )
        async with self._sessions() as session:
            orphans = [
                d.id
                for d in await AiTeacherRepository(session).orphaned_uploads(now - ORPHAN_AFTER)
                if d.id not in ids
            ]
        for document_id in orphans:
            if await self._queue.peek_upload(str(document_id)) is None:
                await self._fail(document_id, "expired")
                failed += 1
            else:
                await self._queue.enqueue("process_document", document_id=str(document_id))
                requeued += 1
        for document_id in ids:
            try:
                await self._store.delete_where(
                    {"document_id": {"$eq": str(document_id)}},
                    namespace=self._settings.vector_user_collection,
                )
            except AiError:
                continue  # the store is down: the orphan check retries it later
            if await self._queue.peek_upload(str(document_id)) is None:
                await self._fail(document_id, "expired")
                failed += 1
                continue
            # Already back to ``uploaded`` by the atomic reclaim; a store outage above leaves it
            # there, and the orphan check queues it on a later run.
            await self._queue.enqueue("process_document", document_id=str(document_id))
            requeued += 1
        return requeued, failed

    async def sweep(self, now: datetime | None = None) -> int:
        """REQ-AIT-002: delete documents past ``retain_until`` (vectors, then rows)."""
        removed = 0
        async with self._sessions() as session, session.begin():
            repo = AiTeacherRepository(session)
            for document in await repo.expired_documents(now or datetime.now(UTC)):
                try:
                    await delete_document(repo, self._store, self._settings, document)
                except AiError:
                    break  # try again on the next sweep; nothing half-deleted
                removed += 1
        return removed
