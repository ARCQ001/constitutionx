"""User documents end to end on a real Chroma store — ADR 0016/0017, REQ-AIT-001–004.

API → worker → real Chroma (on-disk, temporary) → retrieval → answer, on the guarded test
database and Redis database 15. Gemini is not called: embeddings are deterministic text hashes
(``hash_embedding``) and answers are scripted, so this proves storage, filtering, ownership,
deletion, expiry and recovery — not live answer quality (reported separately).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update

from app.ai.client import AiUnavailable, Usage
from app.ai.retrieval import ChromaStore
from app.ai.runtime import AiRuntime
from app.db.models.ai_teacher import (
    PageTextStatus,
    UserDocument,
    UserDocumentPage,
    UserDocumentStatus,
)
from app.services.ai_account_data import export_ai_data, purge_ai_data
from app.services.user_document_service import STUCK_AFTER, DocumentProcessor
from tests.ai_fakes import FakeProvider, answer, pdf_bytes
from tests.ai_teacher.conftest import BASE, Ai
from tests.ai_teacher.test_ai_teacher_api import ask, upload
from tests.articles.conftest import auth
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.unit.test_chroma_store import HASH_MODEL, hash_embedding
from tests.unit.test_chroma_store import client as chroma_client

USER = "constitutionx-user-documents"


class HashProvider(FakeProvider):
    async def embed(
        self, texts: list[str], *, kind: str, titles: list[str] | None = None
    ) -> tuple[list[list[float]], Usage]:
        self.embeds += 1
        return [hash_embedding(t) for t in texts], Usage("hash", 0, 0, 0, 0)


@pytest.fixture
def chroma(app: FastAPI, tmp_path: Path) -> tuple[HashProvider, ChromaStore]:
    provider = HashProvider()
    # Thresholds are model-specific: hash vectors measure word overlap only, so this test
    # uses a threshold suited to them, not the Gemini one (calibrated separately).
    app.state.settings = app.state.settings.model_copy(
        update={"retrieval_min_score": 0.2, "embedding_model": HASH_MODEL}
    )
    store = ChromaStore(app.state.settings, chroma_client(tmp_path))
    app.state.ai_runtime = AiRuntime(provider, store)
    return provider, store


def worker(app: FastAPI, provider: Any, store: ChromaStore) -> DocumentProcessor:
    s = app.state
    return DocumentProcessor(s.database.sessions, s.job_queue, s.redis, provider, store, s.settings)


NOTES = pdf_bytes(
    [
        "Synthetic notes: personal liberty and life are protected, says my teacher.",
        "",
        "Synthetic notes page three: equality before law applies to every person.",
    ]
)


async def vector_ids(store: ChromaStore, document_id: str) -> list[str]:
    matches = await store.query(
        hash_embedding("synthetic notes liberty equality"),
        namespace=USER,
        top_k=20,
        filter={"document_id": {"$eq": document_id}},
    )
    return [m.id for m in matches]


async def test_upload_index_answer_isolate_and_delete_on_real_chroma(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()

    assert (
        await worker(app, provider, store).process(uuid.UUID(document["id"]))
        == UserDocumentStatus.READY
    )
    ids = await vector_ids(store, document["id"])
    assert ids  # real vectors in Chroma, tagged with the owner

    provider.answers = [answer(("Your document says liberty is protected.", [ids[0]]))]
    asked = await ask(
        client, reader, "What do my notes say about liberty?", document_ids=[document["id"]]
    )
    assert asked.status_code == 201
    cited = asked.json()["data"]["reply"]["answer"]["document_citations"]
    assert cited and cited[0]["document_id"] == document["id"] and cited[0]["page_from"] >= 1
    assert asked.json()["data"]["reply"]["unavailable_document_ids"] == []
    thread_url = f"{BASE}/threads/{asked.json()['data']['thread_id']}"

    other = await sign_in(client, ai.database, "chroma-other@example.org")
    theirs = (
        await upload(
            client, other, pdf_bytes(["Other user synthetic text about liberty and life."])
        )
    ).json()["data"]
    await app.state.job_queue.take()
    await worker(app, provider, store).process(uuid.UUID(theirs["id"]))
    stolen = await ask(client, other, "liberty", document_ids=[document["id"]])
    assert stolen.status_code == 404  # another owner's document id is not theirs to use

    deleted = await client.delete(f"{BASE}/documents/{document['id']}", headers=auth(reader))
    assert deleted.status_code == 204
    assert await vector_ids(store, document["id"]) == []  # gone from Chroma
    assert await vector_ids(store, theirs["id"])  # the other user's vectors untouched

    # C13: the saved conversation keeps its answer but marks the deleted source.
    saved = (await client.get(thread_url, headers=auth(reader))).json()["data"]["messages"][-1]
    assert saved["answer"] == asked.json()["data"]["reply"]["answer"]  # answer kept
    assert saved["unavailable_document_ids"] == [document["id"]]
    assert "no longer available" in saved["unavailable_note"]


async def test_an_expired_document_is_never_retrieved_and_the_sweep_removes_it(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    processor = worker(app, provider, store)
    await processor.process(uuid.UUID(document["id"]))
    ids = await vector_ids(store, document["id"])
    provider.answers = [answer(("Your notes mention equality.", [ids[0]]))]
    before = await ask(client, reader, "What do my notes say?", document_ids=[document["id"]])
    assert before.status_code == 201
    past = datetime.now(UTC) - timedelta(minutes=1)
    await execute(ai.database, update(UserDocument).values(retain_until=past))

    asked = await ask(client, reader, "notes?", document_ids=[document["id"]])
    assert asked.status_code == 404  # expired: excluded before the sweep runs
    thread_url = f"{BASE}/threads/{before.json()['data']['thread_id']}"
    saved = (await client.get(thread_url, headers=auth(reader))).json()["data"]["messages"][-1]
    assert saved["unavailable_document_ids"] == [document["id"]]  # expired, before the sweep (C13)

    assert await processor.sweep() == 1
    assert await vector_ids(store, document["id"]) == []


async def test_a_worker_restart_requeues_or_fails_interrupted_documents(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    provider, store = chroma
    kept = (await upload(client, reader, NOTES)).json()["data"]
    lost = (
        await upload(
            client, reader, pdf_bytes(["Second synthetic document about equality."]), "two.pdf"
        )
    ).json()["data"]
    while await app.state.job_queue.take():
        pass
    # A crash mid-run: both left "processing"; one upload's bytes have since expired.
    await execute(ai.database, update(UserDocument).values(status=UserDocumentStatus.PROCESSING))
    await app.state.job_queue.discard_upload(lost["id"])

    requeued, failed = await worker(app, provider, store).recover()

    assert (requeued, failed) == (1, 1)
    assert (await app.state.job_queue.take()) == {
        "document_id": kept["id"],
        "kind": "process_document",
    }
    assert (
        await worker(app, provider, store).process(uuid.UUID(kept["id"]))
        == UserDocumentStatus.READY
    )
    listed = {
        d["id"]: d
        for d in (await client.get(f"{BASE}/documents", headers=auth(reader))).json()["data"]
    }
    assert listed[lost["id"]]["status"] == "failed"


async def test_account_purge_removes_vectors_first_and_retries_after_a_store_failure(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C9 / REQ-ACC-004: vectors before rows; a failed run deletes nothing and can be retried."""
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    await worker(app, provider, store).process(uuid.UUID(document["id"]))
    ids = await vector_ids(store, document["id"])
    provider.answers = [answer(("Your notes mention liberty.", [ids[0]]))]
    asked = await ask(
        client, reader, "What do my notes say about liberty?", document_ids=[document["id"]]
    )
    assert asked.status_code == 201
    pending = await upload(client, reader, pdf_bytes(["Unprocessed synthetic page."]), "p.pdf")
    pending_id = pending.json()["data"]["id"]
    user_id, s = reader.user_id, app.state

    async def down(*args: Any, **kwargs: Any) -> None:
        raise AiUnavailable("store down")

    with monkeypatch.context() as patch:
        patch.setattr(store, "delete", down)
        async with s.database.sessions() as session:
            with pytest.raises(AiUnavailable):
                await purge_ai_data(session, store, s.job_queue, s.settings, user_id)
            await session.rollback()
    assert await vector_ids(store, document["id"]) == ids  # nothing deleted
    async with s.database.sessions() as session:
        exported = await export_ai_data(session, user_id)
    assert len(exported["threads"]) == 1 and len(exported["documents"]) == 2
    flat = json.dumps(exported)
    assert ids[0] not in flat  # no chunk ids
    assert "Synthetic notes" in flat  # the user's own retained text (owner decision 2026-10-19)

    async with s.database.sessions() as session:
        await purge_ai_data(session, store, s.job_queue, s.settings, user_id)
        await session.commit()
        assert await export_ai_data(session, user_id) == {"threads": [], "documents": []}
    assert await vector_ids(store, document["id"]) == []
    assert await s.job_queue.peek_upload(pending_id) is None  # staged bytes gone too


async def test_the_account_export_covers_ai_data_and_only_the_callers_data(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    """REQ-ACC-008 + v3.5 C9: own data only, no credentials, no document text; 1 per day."""
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    await worker(app, provider, store).process(uuid.UUID(document["id"]))
    ids = await vector_ids(store, document["id"])
    provider.answers = [answer(("Your notes mention liberty.", [ids[0]]))]
    question = "What do my notes say about liberty?"
    assert (await ask(client, reader, question, document_ids=[document["id"]])).status_code == 201
    other = await sign_in(client, ai.database, "export-other@example.org")
    await upload(client, other, pdf_bytes(["Other user's synthetic export text."]), "theirs.pdf")

    first = await client.get("/api/v1/auth/me/export", headers=auth(reader))
    assert first.status_code == 200
    data = first.json()["data"]
    assert data["profile"]["email"] == "reader@example.org"
    for section in (
        "progress_items",
        "xp_events",
        "bookmarks",
        "quiz_attempts",
        "role_play_sessions",
        "scenario_sessions",
        "video_progress",
    ):
        assert isinstance(data[section], list)
    threads = data["ai_teacher"]["threads"]
    assert [m["content"] for m in threads[0]["messages"]][0] == question
    [doc] = data["ai_teacher"]["documents"]
    assert doc["filename"] == "notes.pdf"
    assert {p["page_number"]: p["text_status"] for p in doc["pages"]} == {
        1: "text",
        2: "empty",
        3: "text",
    }
    first_text = doc["extracted_text"][0]
    assert first_text["page_from"] == 1 and first_text["source"] == "text_layer"
    assert "Synthetic notes" in first_text["text"]
    flat = json.dumps(data)
    for absent in ("password", "Other user", "theirs.pdf", "export-other", ids[0]):
        assert absent not in flat

    again = await client.get("/api/v1/auth/me/export", headers=auth(reader))
    assert again.status_code == 429 and int(again.headers["Retry-After"]) > 0


async def test_exported_text_marks_ocr_pages_and_skips_expired_documents(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    await worker(app, provider, store).process(uuid.UUID(document["id"]))
    # As if page 1 had been read by OCR (the OCR path itself is covered in test_pdf_ocr).
    await execute(
        ai.database,
        update(UserDocumentPage)
        .where(UserDocumentPage.page_number == 1)
        .values(text_status=PageTextStatus.OCR),
    )
    async with app.state.database.sessions() as session:
        exported = await export_ai_data(session, reader.user_id)
    chunks = exported["documents"][0]["extracted_text"]
    assert chunks[0]["source"] == "ocr" and chunks[0]["page_from"] == 1

    past = datetime.now(UTC) - timedelta(minutes=1)
    await execute(ai.database, update(UserDocument).values(retain_until=past))
    async with app.state.database.sessions() as session:
        expired = (await export_ai_data(session, reader.user_id))["documents"][0]
    assert expired["extracted_text"] == [] and "expired" in expired["extracted_text_note"]


async def test_lost_jobs_are_requeued_once_and_running_jobs_are_left_alone(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: tuple[HashProvider, ChromaStore],
) -> None:
    """A job taken from the queue but never started (crash, or Redis restarted) is not lost;
    a duplicate is harmless; periodic recovery never steals a job that is still running."""
    provider, store = chroma
    lost = (await upload(client, reader, NOTES)).json()["data"]
    assert await app.state.job_queue.take() is not None  # taken, then the worker "dies"
    processor = worker(app, provider, store)
    # Too recent to be an orphan: nothing happens yet.
    assert await processor.recover(STUCK_AFTER) == (0, 0)
    old = datetime.now(UTC) - timedelta(minutes=5)
    await execute(ai.database, update(UserDocument).values(updated_at=old))
    assert await processor.recover(STUCK_AFTER) == (1, 0)
    job = await app.state.job_queue.take()
    assert job == {"document_id": lost["id"], "kind": "process_document"}
    assert await processor.process(uuid.UUID(lost["id"])) == UserDocumentStatus.READY
    assert await processor.process(uuid.UUID(lost["id"])) is None  # duplicate: no second run

    running = (
        await upload(client, reader, pdf_bytes(["Another synthetic page."]), "two.pdf")
    ).json()["data"]
    await app.state.job_queue.take()
    await execute(
        ai.database,
        update(UserDocument)
        .where(UserDocument.id == uuid.UUID(running["id"]))
        .values(status=UserDocumentStatus.PROCESSING),
    )
    assert await processor.recover(STUCK_AFTER) == (0, 0)  # updated just now: still running
    assert await app.state.job_queue.take() is None
