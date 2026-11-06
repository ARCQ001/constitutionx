"""AI Teacher persistence — §10.8 (spec v3.5), REQ-AIT-001; ADR 0016.

Database access only. Every read that a user can trigger is scoped to its owner: another
owner's thread, message or document is simply not found, so it surfaces as 404 and its
existence is never revealed.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.ai_teacher import (
    AiMessage,
    AiReport,
    AiThread,
    UserDocument,
    UserDocumentChunk,
    UserDocumentPage,
    UserDocumentStatus,
)
from app.db.models.content import Article, Case, ContentSource
from app.db.models.enums import VerificationStatus


class AiTeacherRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @property
    def session(self) -> AsyncSession:
        return self._session

    # ------------------------------------------------------------------ threads

    async def thread(self, user_id: uuid.UUID, thread_id: uuid.UUID) -> AiThread | None:
        return (
            await self._session.execute(
                select(AiThread).where(AiThread.id == thread_id, AiThread.user_id == user_id)
            )
        ).scalar_one_or_none()

    async def threads(self, user_id: uuid.UUID, limit: int = 50) -> Sequence[AiThread]:
        return (
            (
                await self._session.execute(
                    select(AiThread)
                    .where(AiThread.user_id == user_id)
                    .order_by(AiThread.updated_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )

    async def add_thread(self, user_id: uuid.UUID, title: str) -> AiThread:
        thread = AiThread(user_id=user_id, title=title)
        self._session.add(thread)
        await self._session.flush()
        return thread

    async def delete_thread(self, thread: AiThread) -> None:
        await self._session.delete(thread)

    async def messages(self, thread_id: uuid.UUID) -> Sequence[AiMessage]:
        return (
            (
                await self._session.execute(
                    select(AiMessage)
                    .where(AiMessage.thread_id == thread_id)
                    .order_by(
                        AiMessage.created_at, AiMessage.role
                    )  # one exchange shares now(): user first
                )
            )
            .scalars()
            .all()
        )

    async def add_message(self, message: AiMessage) -> AiMessage:
        self._session.add(message)
        await self._session.flush()
        return message

    async def message(self, user_id: uuid.UUID, message_id: uuid.UUID) -> AiMessage | None:
        return (
            await self._session.execute(
                select(AiMessage).where(AiMessage.id == message_id, AiMessage.user_id == user_id)
            )
        ).scalar_one_or_none()

    async def add_report(self, report: AiReport) -> AiReport:
        self._session.add(report)
        await self._session.flush()
        return report

    # ------------------------------------------------------------------ documents

    async def document(
        self, user_id: uuid.UUID, document_id: uuid.UUID, *, lock: bool = False
    ) -> UserDocument | None:
        statement = select(UserDocument).where(
            UserDocument.id == document_id, UserDocument.user_id == user_id
        )
        if lock:
            statement = statement.with_for_update()
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def document_by_id(self, document_id: uuid.UUID) -> UserDocument | None:
        """For the worker only: the job names the document; the owner is on the row."""
        return await self._session.get(UserDocument, document_id, with_for_update=True)

    async def documents(self, user_id: uuid.UUID) -> Sequence[UserDocument]:
        return (
            (
                await self._session.execute(
                    select(UserDocument)
                    .where(UserDocument.user_id == user_id)
                    .order_by(UserDocument.created_at.desc())
                )
            )
            .scalars()
            .all()
        )

    async def document_count(self, user_id: uuid.UUID) -> int:
        count = await self._session.scalar(
            select(func.count()).select_from(UserDocument).where(UserDocument.user_id == user_id)
        )
        return int(count or 0)

    async def document_by_hash(self, user_id: uuid.UUID, sha256: str) -> UserDocument | None:
        return (
            await self._session.execute(
                select(UserDocument).where(
                    UserDocument.user_id == user_id, UserDocument.sha256 == sha256
                )
            )
        ).scalar_one_or_none()

    async def add_document(self, document: UserDocument) -> UserDocument:
        self._session.add(document)
        await self._session.flush()
        return document

    async def ready_documents(
        self, user_id: uuid.UUID, ids: Sequence[uuid.UUID]
    ) -> Sequence[UserDocument]:
        return (
            (
                await self._session.execute(
                    select(UserDocument).where(
                        UserDocument.user_id == user_id,
                        UserDocument.id.in_(list(ids)),
                        UserDocument.status == UserDocumentStatus.READY,
                        UserDocument.retain_until
                        > func.now(),  # expired: never retrieved (REQ-AIT-002)
                    )
                )
            )
            .scalars()
            .all()
        )

    async def live_document_ids(
        self, user_id: uuid.UUID, ids: Sequence[uuid.UUID]
    ) -> set[uuid.UUID]:
        """Of ``ids``, the caller's documents that still exist and have not expired (C13)."""
        if not ids:
            return set()
        rows = await self._session.execute(
            select(UserDocument.id).where(
                UserDocument.user_id == user_id,
                UserDocument.id.in_(list(ids)),
                UserDocument.retain_until > func.now(),
            )
        )
        return set(rows.scalars().all())

    async def pages(self, document_id: uuid.UUID) -> Sequence[UserDocumentPage]:
        return (
            (
                await self._session.execute(
                    select(UserDocumentPage)
                    .where(UserDocumentPage.document_id == document_id)
                    .order_by(UserDocumentPage.page_number)
                )
            )
            .scalars()
            .all()
        )

    async def chunk_ids(self, document_id: uuid.UUID) -> list[str]:
        return list(
            (
                await self._session.execute(
                    select(UserDocumentChunk.chunk_id).where(
                        UserDocumentChunk.document_id == document_id
                    )
                )
            ).scalars()
        )

    async def owned_chunks(
        self, user_id: uuid.UUID, chunk_ids: Sequence[str]
    ) -> Sequence[tuple[UserDocumentChunk, str]]:
        """REQ-AIT-004: the caller's own chunks for these ids, with their filename."""
        if not chunk_ids:
            return []
        rows = await self._session.execute(
            select(UserDocumentChunk, UserDocument.filename)
            .join(UserDocument, UserDocument.id == UserDocumentChunk.document_id)
            .where(
                UserDocumentChunk.user_id == user_id,
                UserDocument.user_id == user_id,
                UserDocument.status == UserDocumentStatus.READY,
                UserDocument.retain_until > func.now(),  # expired: never retrieved (REQ-AIT-002)
                UserDocumentChunk.chunk_id.in_(list(chunk_ids)),
            )
        )
        return [(chunk, filename) for chunk, filename in rows.all()]

    async def document_chunks(
        self, user_id: uuid.UUID, document_ids: Sequence[uuid.UUID]
    ) -> Sequence[tuple[UserDocumentChunk, str]]:
        rows = await self._session.execute(
            select(UserDocumentChunk, UserDocument.filename)
            .join(UserDocument, UserDocument.id == UserDocumentChunk.document_id)
            .where(
                UserDocument.user_id == user_id,
                UserDocument.status == UserDocumentStatus.READY,
                UserDocument.retain_until > func.now(),  # expired: never retrieved (REQ-AIT-002)
                UserDocument.id.in_(list(document_ids)),
            )
            .order_by(UserDocument.created_at, UserDocumentChunk.chunk_index)
        )
        return [(chunk, filename) for chunk, filename in rows.all()]

    async def stuck_documents(
        self, untouched_since: datetime | None = None
    ) -> Sequence[UserDocument]:
        """Documents left ``processing`` (by a stopped worker or an interrupted job). With
        ``untouched_since``, only those not updated since then, so a job still running in
        another worker is never taken for stuck."""
        statement = select(UserDocument).where(UserDocument.status == UserDocumentStatus.PROCESSING)
        if untouched_since is not None:
            statement = statement.where(UserDocument.updated_at < untouched_since)
        return (await self._session.execute(statement)).scalars().all()

    async def orphaned_uploads(self, untouched_since: datetime) -> Sequence[UserDocument]:
        """Documents still ``uploaded`` well after upload: their job was lost (taken from the
        queue before a crash, or dropped with a restarted Redis)."""
        return (
            (
                await self._session.execute(
                    select(UserDocument).where(
                        UserDocument.status == UserDocumentStatus.UPLOADED,
                        UserDocument.updated_at < untouched_since,
                    )
                )
            )
            .scalars()
            .all()
        )

    async def expired_documents(self, now: datetime, limit: int = 50) -> Sequence[UserDocument]:
        return (
            (
                await self._session.execute(
                    select(UserDocument)
                    .where(UserDocument.retain_until < now)
                    .order_by(UserDocument.retain_until)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )

    async def delete_document(self, document: UserDocument) -> None:
        await self._session.execute(delete(UserDocument).where(UserDocument.id == document.id))

    # ------------------------------------------------------------------ facts

    async def verified_articles(self, source_id: uuid.UUID) -> frozenset[str]:
        rows = await self._session.execute(
            select(Article.number).where(
                Article.source_id == source_id,
                Article.verification_status == VerificationStatus.VERIFIED,
                Article.superseded_by_id.is_(None),
            )
        )
        return frozenset(rows.scalars())

    async def all_article_numbers(self) -> frozenset[str]:
        return frozenset((await self._session.execute(select(Article.number))).scalars())

    async def case_names(self) -> frozenset[str]:
        rows = await self._session.execute(select(Case.name).where(Case.name.is_not(None)))
        return frozenset(name for name in rows.scalars() if name)

    async def source(self, document: str, version: str) -> ContentSource | None:
        return (
            await self._session.execute(
                select(ContentSource).where(
                    ContentSource.document == document, ContentSource.version == version
                )
            )
        ).scalar_one_or_none()
