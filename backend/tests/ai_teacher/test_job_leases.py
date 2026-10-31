"""Job leases for documents — atomic claims, heartbeats, crash recovery, lost leases.

On the guarded test database and Redis database 15, with a real temporary Chroma store.
Extraction is slowed down artificially (a sleeping wrapper around ``read_pages``) so that a
"long OCR job" can be observed while it runs; heartbeats are shortened to fractions of a second.
"""

from __future__ import annotations

# ``chroma`` is the real temporary Chroma fixture from the end-to-end document tests.
import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from app.db.models.ai_teacher import UserDocument, UserDocumentStatus
from app.services import user_document_service
from app.workers import lease as lease_module
from tests.ai_teacher.conftest import Ai
from tests.ai_teacher.test_ai_teacher_api import upload
from tests.ai_teacher.test_documents_chroma import (
    NOTES,
    chroma,
    vector_ids,
    worker,
)
from tests.auth.conftest import SignedIn, execute

__all__ = ["chroma"]


def slow_extraction(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    real = getattr(user_document_service, "read_pages")  # noqa: B009 — patched below

    def slow(*args: Any, **kwargs: Any) -> Any:
        time.sleep(seconds)  # runs in a worker thread, like real OCR
        return real(*args, **kwargs)

    monkeypatch.setattr(user_document_service, "read_pages", slow)


async def status_of(ai: Ai, document_id: str) -> tuple[UserDocumentStatus, datetime]:
    rows = await execute(
        ai.database,
        select(UserDocument.status, UserDocument.updated_at).where(
            UserDocument.id == uuid.UUID(document_id)
        ),
    )
    return rows[0]["status"], rows[0]["updated_at"]


async def test_two_workers_claiming_one_document_process_it_once(
    app: FastAPI, client: AsyncClient, reader: SignedIn, ai: Ai, chroma: Any
) -> None:
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    a, b = worker(app, provider, store), worker(app, provider, store)
    results = await asyncio.gather(
        a.process(uuid.UUID(document["id"])), b.process(uuid.UUID(document["id"]))
    )
    assert results.count(UserDocumentStatus.READY) == 1 and results.count(None) == 1


async def test_a_long_job_heartbeats_and_periodic_recovery_leaves_it_alone(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider, store = chroma
    monkeypatch.setattr(lease_module, "HEARTBEAT_SECONDS", 0.05)
    slow_extraction(monkeypatch, 0.6)
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    processor = worker(app, provider, store)
    job = asyncio.create_task(processor.process(uuid.UUID(document["id"])))
    await asyncio.sleep(0.15)
    _, first = await status_of(ai, document["id"])
    await asyncio.sleep(0.2)
    status, later = await status_of(ai, document["id"])
    assert status == UserDocumentStatus.PROCESSING and later > first  # heartbeat advanced it
    # "Untouched for 0.15 s" would take a job without heartbeat; this one keeps its lease.
    assert await processor.recover(timedelta(seconds=0.15)) == (0, 0)
    assert await job == UserDocumentStatus.READY
    assert await app.state.job_queue.take() is None  # nothing was requeued


async def test_a_crash_after_processing_started_is_recovered_exactly_once(
    app: FastAPI, client: AsyncClient, reader: SignedIn, ai: Ai, chroma: Any
) -> None:
    provider, store = chroma
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    # The worker claimed it and died: processing, no heartbeat for 20 minutes.
    await execute(
        ai.database,
        update(UserDocument).values(
            status=UserDocumentStatus.PROCESSING,
            updated_at=datetime.now(UTC) - timedelta(minutes=20),
        ),
    )
    a, b = worker(app, provider, store), worker(app, provider, store)
    results = await asyncio.gather(
        a.recover(timedelta(minutes=15)), b.recover(timedelta(minutes=15))
    )
    assert sorted(results) == [(0, 0), (1, 0)]  # one recoverer claims it, atomically
    job = await app.state.job_queue.take()
    assert job == {"document_id": document["id"], "kind": "process_document"}
    assert await app.state.job_queue.take() is None
    assert await a.process(uuid.UUID(document["id"])) == UserDocumentStatus.READY


async def test_a_stalled_worker_that_lost_its_lease_writes_nothing(
    app: FastAPI,
    client: AsyncClient,
    reader: SignedIn,
    ai: Ai,
    chroma: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A worker stalls (no heartbeat), recovery reclaims the job, a second worker finishes
    it; when the first worker wakes up it must not overwrite the result or delete vectors."""
    provider, store = chroma
    monkeypatch.setattr(lease_module, "HEARTBEAT_SECONDS", 0.05)
    document = (await upload(client, reader, NOTES)).json()["data"]
    await app.state.job_queue.take()
    stalled = worker(app, provider, store)

    # The stalled worker's heartbeat never renews (as if its process were frozen).
    async def frozen(self: lease_module.Lease) -> bool:
        return True

    slow_extraction(monkeypatch, 0.8)
    with monkeypatch.context() as patch:
        patch.setattr(lease_module.Lease, "renew", frozen)
        first = asyncio.create_task(stalled.process(uuid.UUID(document["id"])))
        await asyncio.sleep(0.3)
        # Recovery sees no heartbeat for 0.2 s and reclaims it.
        assert await stalled.recover(timedelta(seconds=0.2)) == (1, 0)
    await app.state.job_queue.take()
    second = await worker(app, provider, store).process(uuid.UUID(document["id"]))
    assert second == UserDocumentStatus.READY
    assert await first is None  # woke up, found the lease gone, wrote nothing
    status, _ = await status_of(ai, document["id"])
    assert status == UserDocumentStatus.READY
    assert await vector_ids(store, document["id"])  # the new owner's vectors are intact
