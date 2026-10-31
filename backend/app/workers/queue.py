"""The Redis-backed job queue and upload staging — §8.2 (background jobs), REQ-AIT-002.

Jobs are small JSON objects on one Redis list (``LPUSH`` to enqueue, ``RPOP`` to take), so
the API never does slow work in a request (REQ-VID-036 applies the same rule to media). A
user document's bytes are staged under ``cx:upload:<document id>`` with a one-hour expiry
read by the worker and deleted when processing ends (or when the key expires), so a
worker restart mid-run can retry; they never reach PostgreSQL.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.redis import RedisClient

QUEUE_KEY = "cx:jobs"
UPLOAD_TTL_SECONDS = 3_600


def upload_key(document_id: str) -> str:
    return f"cx:upload:{document_id}"


class JobQueue:
    def __init__(self, redis: RedisClient) -> None:
        self._redis = redis

    async def enqueue(self, kind: str, **payload: Any) -> None:
        job = json.dumps({"kind": kind, **payload}, sort_keys=True)
        await self._redis.run(lambda r: r.lpush(QUEUE_KEY, job))

    async def take(self) -> dict[str, Any] | None:
        raw = await self._redis.run(lambda r: r.rpop(QUEUE_KEY))
        if not isinstance(raw, (bytes, str)):
            return None
        job: dict[str, Any] = json.loads(raw)
        return job

    async def stage_upload(self, document_id: str, content: bytes) -> None:
        await self._redis.run(
            lambda r: r.set(upload_key(document_id), content, ex=UPLOAD_TTL_SECONDS)
        )

    async def peek_upload(self, document_id: str) -> bytes | None:
        """The staged bytes, left in place (removed by ``discard_upload`` when done)."""
        content = await self._redis.run(lambda r: r.get(upload_key(document_id)))
        return content if isinstance(content, bytes) else None

    async def take_upload(self, document_id: str) -> bytes | None:
        content = await self._redis.run(lambda r: r.getdel(upload_key(document_id)))
        return content if isinstance(content, bytes) else None

    async def discard_upload(self, document_id: str) -> None:
        await self._redis.run(lambda r: r.delete(upload_key(document_id)))
