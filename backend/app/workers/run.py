"""The background worker process — §8.2, REQ-ING-009, REQ-AIT-002; ADR 0016.

Run from ``backend/`` with the same environment as the API::

    python -m app.workers.run

It takes jobs from the Redis queue one at a time: user documents (when
``AI_DOCUMENTS_ENABLED``; expired ones are swept every ten minutes) and video transcoding (when
media storage is configured, REQ-VID-036). A job for a switched-off feature is not processed
(REQ-COST-004). With neither configured it refuses to start. It logs job kinds and outcomes,
never document text, filenames or keys.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid

from app.ai.client import GeminiClient
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore
from app.core.config import load_settings_or_exit
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.redis import RedisClient
from app.db.session import Database
from app.media.storage import build_storage
from app.services.user_document_service import STUCK_AFTER, DocumentProcessor
from app.workers import video
from app.workers.queue import JobQueue

_log = logging.getLogger("app.worker")
SWEEP_SECONDS = 600
IDLE_SECONDS = 1.0
BACKOFF_MAX_SECONDS = 30


async def main() -> int:
    settings = load_settings_or_exit()
    configure_logging(settings.log_level)
    storage = build_storage(settings)
    if not settings.ai_documents_enabled and storage is None:
        _log.error("worker_refused_nothing_enabled")
        return 78
    database = Database(settings)
    redis = RedisClient(settings)
    queue = JobQueue(redis)
    processor = (
        DocumentProcessor(
            database.sessions,
            queue,
            redis,
            GeminiClient(settings, DailyQuota(redis, settings)),
            ChromaStore(settings),
            settings,
        )
        if settings.ai_documents_enabled
        else None
    )
    videos = video.VideoProcessor(database.sessions, queue, storage) if storage else None
    last_sweep = 0.0
    requeued, failed = await processor.recover() if processor else (0, 0)  # restart recovery
    videos_requeued = await videos.recover() if videos else 0
    _log.info(
        "worker_started",
        extra={"requeued": requeued, "failed": failed, "videos_requeued": videos_requeued},
    )
    failures = 0
    try:
        while True:
            try:
                if time.monotonic() - last_sweep > SWEEP_SECONDS:
                    # Periodic, not only at start: an interrupted job (a Redis blip while
                    # this process kept running) or a lost queue entry is picked up again.
                    if processor:
                        removed = await processor.sweep()
                        _log.info("retention_sweep", extra={"removed": removed})
                        await processor.recover(STUCK_AFTER)
                    if videos:
                        await videos.recover(STUCK_AFTER)
                    last_sweep = time.monotonic()
                job = await queue.take()
                if job is None:
                    await asyncio.sleep(IDLE_SECONDS)
                    continue
                if job.get("kind") == video.KIND and videos:
                    started = time.perf_counter()
                    result = await videos.process(uuid.UUID(job["video_id"]))
                    _log.info(
                        "video_processed",
                        extra={
                            "status": result.value if result else "skipped",
                            "latency_ms": int((time.perf_counter() - started) * 1000),
                        },
                    )
                elif job.get("kind") == "process_document" and processor:
                    started = time.perf_counter()
                    status = await processor.process(uuid.UUID(job["document_id"]))
                    _log.info(
                        "document_processed",
                        extra={
                            "status": status.value if status else "skipped",
                            "latency_ms": int((time.perf_counter() - started) * 1000),
                        },
                    )
                else:
                    _log.error("unknown_job_kind")
            except AppError:
                # Redis or the database briefly unreachable: back off and carry on rather
                # than exit (interrupted documents are failed or requeued by recover()).
                failures += 1
                _log.warning("worker_upstream_unavailable", extra={"kind": str(failures)})
                await asyncio.sleep(min(BACKOFF_MAX_SECONDS, 2**failures))
                continue
            failures = 0
    finally:
        await redis.close()
        await database.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
