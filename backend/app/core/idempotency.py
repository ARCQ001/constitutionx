"""Request idempotency — §9.5 (REQ-API-009), REQ-CACHE-006, REQ-QZ-005; spec v3.4, ADR 0014.

Retryable writes (``POST /progress/events``, ``POST /quizzes/{id}/attempts``) take an
``Idempotency-Key`` header: exactly one, 8–128 characters of ``A-Z a-z 0-9 . _ : -``.
A missing, repeated or malformed key is 400 ``VALIDATION_FAILED``, naming the header,
never echoing it.

**PostgreSQL is authoritative.** ``request_idempotency`` holds one row per
``(user_id, endpoint, idempotency_key)`` with the payload fingerprint (target resource
included) and the original business result, written in the *same transaction* as the
request's effects (``app/repositories/idempotency_repo.py``). So:

- the same key and payload return the stored result and apply nothing;
- the same key with another payload is 409 ``CONFLICT_IDEMPOTENCY_KEY_REUSED``, at any
  age, whatever Redis holds;
- a request that rolls back leaves no row, so its retry is a first request and keeps
  every reward it is eligible for;
- rows have no expiry: they go with the account (``ON DELETE CASCADE``), and any other
  retention waits for an approved retry-horizon policy.

**Redis is a result cache only** (``ResultCache``), filled after a commit with the
committed binding and result, for 24 hours (§9.5's replay window). A hit can only repeat
what PostgreSQL committed; a miss, a lost key or any Redis failure falls through to the
database. A cache write failing after the commit is logged and changes nothing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Header, Request
from pydantic import JsonValue
from redis.asyncio import Redis

from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.db.models.enums import IdempotencyEndpoint as Endpoint
from app.schemas.envelope import ErrorDetail

__all__ = [
    "CACHE_SECONDS",
    "HEADER",
    "KEY_PATTERN",
    "Cached",
    "Endpoint",
    "ResultCache",
    "fingerprint",
    "idempotency_key",
    "key_reused",
]

HEADER = "Idempotency-Key"
KEY_PATTERN = r"^[A-Za-z0-9._:-]{8,128}$"
#: How long a committed result stays in the cache: the §9.5 replay window.
CACHE_SECONDS = 86_400

_log = logging.getLogger("app.idempotency")


@dataclass(frozen=True, slots=True)
class Cached:
    """A committed binding as the cache holds it."""

    fingerprint: str
    result: dict[str, Any]


def idempotency_key(
    request: Request,
    key: Annotated[str, Header(alias=HEADER, pattern=KEY_PATTERN)],
) -> str:
    """The request's one valid ``Idempotency-Key`` (documented in OpenAPI by ``Header``)."""
    if len(request.headers.getlist(HEADER)) != 1:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            details=[ErrorDetail(field=HEADER, issue="must be given only once")],
        )
    return key


def fingerprint(payload: JsonValue) -> str:
    """A canonical digest of a JSON payload: key order and spacing do not matter."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def key_reused() -> AppError:
    return AppError(ErrorCode.CONFLICT_IDEMPOTENCY_KEY_REUSED)


def _cache_key(endpoint: Endpoint, user_id: uuid.UUID, key: str) -> str:
    digest = hashlib.sha256(f"{endpoint.value}:{user_id}:{key}".encode()).hexdigest()
    return f"cx:idem:{{{digest}}}"


class ResultCache:
    """Committed results in Redis for 24 hours. Never the source of truth."""

    def __init__(self, redis: RedisClient) -> None:
        self._redis = redis

    async def get(self, endpoint: Endpoint, user_id: uuid.UUID, key: str) -> Cached | None:
        """The cached binding, or None on a miss or any Redis failure."""
        name = _cache_key(endpoint, user_id, key)

        async def read(client: Redis) -> Any:
            return await client.get(name)

        try:
            raw = await self._redis.run(read)
        except AppError:
            _log.warning("idempotency_cache_unavailable")  # the database decides
            return None
        if raw is None:
            return None
        try:
            value = json.loads(raw)
            return Cached(str(value["fp"]), dict(value["result"]))
        except (ValueError, KeyError, TypeError):
            _log.warning("idempotency_cache_unreadable")
            return None

    async def put(
        self,
        endpoint: Endpoint,
        user_id: uuid.UUID,
        key: str,
        payload_fingerprint: str,
        result: JsonValue,
    ) -> None:
        """Cache a committed result. A failure is logged, never raised: it is after the
        commit, and the database already holds the durable answer."""
        name = _cache_key(endpoint, user_id, key)
        value = json.dumps({"fp": payload_fingerprint, "result": result}, separators=(",", ":"))

        async def write(client: Redis) -> Any:
            return await client.set(name, value, ex=CACHE_SECONDS)

        try:
            await self._redis.run(write)
        except AppError:
            _log.warning("idempotency_result_not_cached")
