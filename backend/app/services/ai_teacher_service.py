"""AI Teacher — conversations and documents (§15, §16, §33, REQ-API-005, REQ-AIT-001–004).

``ask`` runs the LangGraph workflow (``app.ai.graphs.ai_teacher``) for one message and
records both sides of the exchange, whatever the outcome, so a thread is complete and every
answer can be diagnosed (REQ-PLAY-019). Outcomes map to the API exactly (REQ-API-005: no
failure is masked as success):

- ``answered`` / ``clarification`` → 201 with the reply;
- ``insufficient_evidence`` → 422 ``AI_INSUFFICIENT_EVIDENCE`` (the refusal and any safe
  suggestions are in the thread, which ``Location`` names);
- ``failed`` → 502 ``AI_CITATION_VALIDATION_FAILED``; a timeout → 504 ``AI_UPSTREAM_TIMEOUT``;
- switched off, over a daily ceiling or a provider down → 503 ``UPSTREAM_UNAVAILABLE``.

Every model and embedding call's tokens and latency are logged per answer (REQ-COST-005);
no question, answer or document text is logged.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.citation import Facts
from app.ai.client import AiError, AiTimeout
from app.ai.corpus import CorpusError, corpus
from app.ai.graphs import ai_teacher as graph
from app.ai.prompts.ai_teacher import PROMPT_VERSION
from app.ai.retrieval import VectorStore
from app.ai.runtime import AiRuntime
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.core.request_context import get_request_id
from app.db.models.ai_teacher import (
    AiMessage,
    AiMessageOutcome,
    AiMessageRole,
    AiReport,
    UserDocument,
    UserDocumentChunk,
    UserDocumentStatus,
)
from app.repositories.ai_teacher_repo import AiTeacherRepository
from app.schemas.ai_teacher import (
    AI_NOTICE,
    DOCUMENT_LABEL,
    SOURCE_UNAVAILABLE,
    DocumentDetail,
    DocumentView,
    MessageView,
    PageView,
    Reply,
    ReportView,
    ThreadItem,
    ThreadView,
)
from app.schemas.jsonb.ai_teacher import AiAnswer, ChunkIdList
from app.services.user_document_service import delete_document
from app.workers.queue import JobQueue

_log = logging.getLogger("app.ai_teacher")
REFUSAL = "I couldn't find enough source material to answer that reliably."


def _not_found() -> AppError:
    return AppError(ErrorCode.RESOURCE_NOT_FOUND)


def _unavailable() -> AppError:
    return AppError(ErrorCode.UPSTREAM_UNAVAILABLE)


def cited_documents(message: AiMessage) -> set[uuid.UUID]:
    return {c.document_id for c in message.answer.document_citations} if message.answer else set()


def message_view(message: AiMessage, live: set[uuid.UUID] | None = None) -> MessageView:
    """``live``: the caller's cited documents that still exist; None means all of them do."""
    assistant = message.role == AiMessageRole.ASSISTANT
    has_documents = bool(message.answer and message.answer.document_citations)
    gone = sorted(cited_documents(message) - live, key=str) if live is not None else []
    return MessageView(
        unavailable_document_ids=gone,
        unavailable_note=SOURCE_UNAVAILABLE if gone else None,
        id=message.id,
        role=message.role.value,
        content=message.content,
        outcome=message.outcome.value if message.outcome else None,
        answer=message.answer,
        created_at=message.created_at,
        notice=AI_NOTICE if assistant else None,
        document_label=DOCUMENT_LABEL if has_documents else None,
    )


def document_view(document: UserDocument) -> DocumentView:
    return DocumentView(
        id=document.id,
        filename=document.filename,
        byte_size=document.byte_size,
        status=document.status.value,
        failure_reason=document.failure_reason,
        page_count=document.page_count,
        text_pages=document.text_pages,
        scanned_pages=document.scanned_pages,
        ocr_pages=document.ocr_pages,
        retain_until=document.retain_until,
        created_at=document.created_at,
    )


class AiTeacherService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        redis: RedisClient,
        runtime: AiRuntime | None,
    ) -> None:
        self._session = session
        self._repo = AiTeacherRepository(session)
        self._settings = settings
        self._redis = redis
        self._runtime = runtime

    # ------------------------------------------------------------------ guards

    def _enabled(self, *, documents: bool = False) -> None:
        """REQ-COST-004: switched off, every AI Teacher endpoint is an honest 503, before any
        table is touched (so it also holds where migration 0010 is not applied)."""
        s = self._settings
        if not s.ai_teacher_enabled or (documents and not s.ai_documents_enabled):
            raise _unavailable()

    def _require(self, *, documents: bool = False) -> AiRuntime:
        self._enabled(documents=documents)
        if self._runtime is None:
            raise _unavailable()
        return self._runtime

    # ------------------------------------------------------------------ messages

    async def ask(
        self,
        user_id: uuid.UUID,
        thread_id: uuid.UUID | None,
        text: str,
        document_ids: list[uuid.UUID],
    ) -> Reply:
        runtime = self._require(documents=bool(document_ids))
        thread = (
            await self._repo.thread(user_id, thread_id)
            if thread_id
            else await self._repo.add_thread(user_id, " ".join(text.split())[:80])
        )
        if thread is None:
            raise _not_found()
        documents = await self._repo.ready_documents(user_id, document_ids) if document_ids else []
        if len(documents) != len(set(document_ids)):
            raise _not_found()
        history = await self._history(thread.id)
        started = time.perf_counter()
        user_message = await self._repo.add_message(
            AiMessage(thread_id=thread.id, user_id=user_id, role=AiMessageRole.USER, content=text)
        )
        try:
            deps = await self._deps(runtime, user_id)
            result = await graph.run(
                deps,
                user_id=str(user_id),
                message=text,
                history=history,
                document_ids=[str(d.id) for d in documents],
                deadline_seconds=self._settings.ai_graph_deadline_seconds,
            )
        except (TimeoutError, AiTimeout):
            await self._record_failure(thread.id, user_id, started, "timeout")
            raise AppError(ErrorCode.AI_UPSTREAM_TIMEOUT) from None
        except (AiError, CorpusError):
            await self._session.rollback()
            raise _unavailable() from None
        reply = await self._record(thread.id, user_id, result, started, deps, documents)
        thread.updated_at = datetime.now(UTC)
        await self._session.commit()
        self._log(result, started)
        return self._outcome(thread.id, user_message, reply, result)

    async def _history(self, thread_id: uuid.UUID) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for message in (await self._repo.messages(thread_id))[-12:]:
            if message.role == AiMessageRole.USER:
                pairs.append(("learner", message.content))
            elif message.outcome == AiMessageOutcome.ANSWERED and message.answer:
                pairs.append(("teacher", message.answer.answer))
        return pairs

    async def _deps(self, runtime: AiRuntime, user_id: uuid.UUID) -> graph.Deps:
        authoritative = corpus()
        sample = next(iter(authoritative.chunks.values()))
        source = await self._repo.source(sample.document, sample.version)
        if source is None:
            raise CorpusError("the authoritative source row is not loaded")
        verified = await self._repo.verified_articles(source.id)
        repo = self._repo

        async def user_chunks(ids: Sequence[str]) -> list[graph.DocumentChunk]:
            return [_doc_chunk(c, name) for c, name in await repo.owned_chunks(user_id, ids)]

        async def document_chunks(ids: Sequence[str]) -> list[graph.DocumentChunk]:
            rows = await repo.document_chunks(user_id, [uuid.UUID(i) for i in ids])
            return [_doc_chunk(c, name) for c, name in rows]

        s = self._settings
        return graph.Deps(
            provider=runtime.provider,
            store=runtime.store,
            corpus=authoritative,
            authoritative_namespace=s.vector_collection,
            user_namespace=s.vector_user_collection,
            top_k=s.retrieval_top_k,
            min_score=s.retrieval_min_score,
            budget=s.rag_context_token_budget,
            verified_articles=verified,
            facts=Facts(
                sources=frozenset({source.id}),
                articles=await repo.all_article_numbers(),
                cases=await repo.case_names(),
            ),
            source_id=source.id,
            user_chunks=user_chunks,
            document_chunks=document_chunks,
        )

    async def _record(
        self,
        thread_id: uuid.UUID,
        user_id: uuid.UUID,
        result: graph.Result,
        started: float,
        deps: graph.Deps,
        documents: Sequence[UserDocument] = (),
    ) -> AiMessage:
        outcome = AiMessageOutcome(result.outcome)
        answer: AiAnswer | None = None
        content = REFUSAL
        if outcome == AiMessageOutcome.ANSWERED and result.answer is not None:
            cited = {c["document_id"] for c in result.document_citations}
            notes = [
                f"Note: {d.scanned_pages} page(s) of {d.filename} are scanned images and were "
                "not read, so this answer does not cover them."
                for d in documents
                if d.scanned_pages and str(d.id) in cited
            ]
            text = "\n\n".join([result.answer.answer, *notes])
            content = text
            answer = AiAnswer.model_validate(
                {
                    "answer": text,
                    "claims": [c.model_dump() for c in result.answer.claims],
                    "citations": result.citations,
                    "document_citations": result.document_citations,
                    "confidence": result.answer.confidence,
                    "follow_up_questions": result.answer.follow_up_questions,
                    "language": result.answer.language,
                },
                strict=False,
            )
        elif outcome == AiMessageOutcome.INSUFFICIENT_EVIDENCE:
            follow_ups = (
                graph.safe_follow_ups(result.answer, result.context, deps.corpus)
                if result.answer
                else []
            )
            answer = AiAnswer(
                answer=REFUSAL,
                claims=[],
                citations=[],
                document_citations=[],
                confidence="low",
                follow_up_questions=follow_ups,
                language=result.answer.language if result.answer else "en",
            )
        elif outcome == AiMessageOutcome.CLARIFICATION:
            content = (
                result.clarifying_question or "Could you say a little more about what you mean?"
            )
        else:
            content = "I couldn't verify sources for that answer, so I'm not showing it."
        return await self._repo.add_message(
            AiMessage(
                thread_id=thread_id,
                user_id=user_id,
                role=AiMessageRole.ASSISTANT,
                content=content,
                outcome=outcome,
                answer=answer,
                prompt_version=PROMPT_VERSION,
                model=",".join(sorted({u.model for u in result.usage})) or None,
                request_id=get_request_id(),
                retrieved_chunk_ids=ChunkIdList(chunk_ids=result.retrieved_ids),
                tokens_in=sum(u.tokens_in for u in result.usage),
                tokens_out=sum(u.tokens_out + u.thought_tokens for u in result.usage),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        )

    async def _record_failure(
        self, thread_id: uuid.UUID, user_id: uuid.UUID, started: float, kind: str
    ) -> None:
        await self._repo.add_message(
            AiMessage(
                thread_id=thread_id,
                user_id=user_id,
                role=AiMessageRole.ASSISTANT,
                content="The AI Teacher took too long to answer. Please try again.",
                outcome=AiMessageOutcome.FAILED,
                prompt_version=PROMPT_VERSION,
                request_id=get_request_id(),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        )
        await self._session.commit()
        _log.warning("ai_teacher_failed", extra={"kind": kind})

    def _outcome(
        self, thread_id: uuid.UUID, user_message: AiMessage, reply: AiMessage, result: graph.Result
    ) -> Reply:
        location = {"Location": f"{self._settings.api_base_path}/ai-teacher/threads/{thread_id}"}
        if result.outcome == "insufficient_evidence":
            raise AppError(ErrorCode.AI_INSUFFICIENT_EVIDENCE, headers=location)
        if result.outcome == "failed":
            raise AppError(ErrorCode.AI_CITATION_VALIDATION_FAILED, headers=location)
        return Reply(
            thread_id=thread_id, user_message=message_view(user_message), reply=message_view(reply)
        )

    def _log(self, result: graph.Result, started: float) -> None:
        total = int((time.perf_counter() - started) * 1000)
        generation = sum(u.latency_ms for u in result.usage)
        _log.info(
            "ai_teacher_answer",
            extra={
                "outcome": result.outcome,
                "latency_ms": total,
                "generation_ms": generation,
                "embedding_ms": result.embedding_ms,
                "vector_ms": result.vector_ms,
                "other_ms": max(0, total - generation - result.embedding_ms - result.vector_ms),
                "tokens_in": sum(u.tokens_in for u in result.usage),
                "tokens_out": sum(u.tokens_out for u in result.usage),
                "thought_tokens": sum(u.thought_tokens for u in result.usage),
                "model_calls": len(result.usage),
                "embedding_calls": result.embedding_calls,
                "retrieved": len(result.retrieved_ids),
                "failures": result.failures[:5],
            },
        )

    # ------------------------------------------------------------------ threads

    async def threads(self, user_id: uuid.UUID) -> list[ThreadItem]:
        self._enabled(documents=False)
        return [
            ThreadItem(id=t.id, title=t.title, updated_at=t.updated_at)
            for t in await self._repo.threads(user_id)
        ]

    async def thread(self, user_id: uuid.UUID, thread_id: uuid.UUID) -> ThreadView:
        self._enabled(documents=False)
        thread = await self._repo.thread(user_id, thread_id)
        if thread is None:
            raise _not_found()
        messages = await self._repo.messages(thread.id)
        cited = set().union(*(cited_documents(m) for m in messages))
        live = await self._repo.live_document_ids(user_id, list(cited))
        return ThreadView(
            id=thread.id, title=thread.title, messages=[message_view(m, live) for m in messages]
        )

    async def delete_thread(self, user_id: uuid.UUID, thread_id: uuid.UUID) -> None:
        self._enabled(documents=False)
        thread = await self._repo.thread(user_id, thread_id)
        if thread is None:
            raise _not_found()
        await self._repo.delete_thread(thread)
        await self._session.commit()

    async def report(self, user_id: uuid.UUID, message_id: uuid.UUID, reason: str) -> ReportView:
        self._enabled()
        message = await self._repo.message(user_id, message_id)
        if message is None or message.role != AiMessageRole.ASSISTANT:
            raise _not_found()
        report = await self._repo.add_report(
            AiReport(
                user_id=user_id,
                message_id=message.id,
                reason=reason,
                request_id=message.request_id,
                prompt_version=message.prompt_version,
                chunk_ids=message.retrieved_chunk_ids,
            )
        )
        await self._session.commit()
        return ReportView(id=report.id, message_id=message.id)

    # ------------------------------------------------------------------ documents

    async def upload(
        self, user_id: uuid.UUID, filename: str, content: bytes, sha256: str, queue: JobQueue
    ) -> tuple[DocumentView, bool]:
        """A new document (True) staged and queued, or the same file already held (False)."""
        self._require(documents=True)
        existing = await self._repo.document_by_hash(user_id, sha256)
        if existing is not None:
            return document_view(existing), False
        if await self._repo.document_count(user_id) >= self._settings.document_max_stored:
            raise AppError(ErrorCode.VALIDATION_FAILED)
        document = await self._repo.add_document(
            UserDocument(
                user_id=user_id,
                filename=filename,
                sha256=sha256,
                byte_size=len(content),
                status=UserDocumentStatus.UPLOADED,
                retain_until=datetime.now(UTC)
                + timedelta(days=self._settings.document_retention_days),
            )
        )
        await queue.stage_upload(str(document.id), content)
        await self._session.commit()
        await queue.enqueue("process_document", document_id=str(document.id))
        return document_view(document), True

    async def documents(self, user_id: uuid.UUID) -> list[DocumentView]:
        self._enabled(documents=True)
        return [document_view(d) for d in await self._repo.documents(user_id)]

    async def document(self, user_id: uuid.UUID, document_id: uuid.UUID) -> DocumentDetail:
        self._enabled(documents=True)
        document = await self._repo.document(user_id, document_id)
        if document is None:
            raise _not_found()
        pages = [
            PageView(page_number=p.page_number, text_status=p.text_status.value)
            for p in await self._repo.pages(document.id)
        ]
        return DocumentDetail(**document_view(document).model_dump(), pages=pages)

    async def delete(
        self, user_id: uuid.UUID, document_id: uuid.UUID, queue: JobQueue, store: VectorStore | None
    ) -> None:
        """REQ-AIT-002: vectors, then rows; a store failure deletes nothing (503)."""
        self._enabled()
        document = await self._repo.document(user_id, document_id, lock=True)
        if document is None:
            raise _not_found()
        if store is None:
            if await self._repo.chunk_ids(document.id):
                raise _unavailable()  # vectors exist and cannot be removed now
        else:
            try:
                await delete_document(self._repo, store, self._settings, document)
            except AiError:
                await self._session.rollback()
                raise _unavailable() from None
        if store is None:
            await self._repo.delete_document(document)
        await queue.discard_upload(str(document.id))
        await self._session.commit()


def _doc_chunk(chunk: UserDocumentChunk, filename: str) -> graph.DocumentChunk:
    return graph.DocumentChunk(
        chunk_id=chunk.chunk_id,
        document_id=str(chunk.document_id),
        filename=filename,
        page_from=chunk.page_from,
        page_to=chunk.page_to,
        text=chunk.text,
        token_count=chunk.token_count,
    )
