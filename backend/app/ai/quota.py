"""Global daily ceilings on outbound AI use — REQ-COST-003 (owner approval 2026-10-19).

Every outbound **attempt** is counted before it is made — each generation request including
its bounded retry, each embedding request (one ``embed_content`` call, whatever its batch
size) — and every document page that enters processing. Counters live in Redis, so the API
and every worker share one count; ``INCRBY`` is atomic, so concurrent processes cannot both
take the last unit. An attempt that would exceed the limit is refused before it is sent
(its increment is undone) and surfaces as ``AiUnavailable`` (an honest 503); if Redis cannot
be reached the attempt is refused too — the ceiling fails closed, never open.

**Effective limit** = the lower of the approved application ceiling (500 generations, 5,000
embedding requests, 1,000 document pages per day) and the provider free-tier limit when one is
configured (``GEMINI_FREE_DAILY_*``; read from AI Studio, the API does not expose it). A ceiling
never allows more than the provider's free quota and never enables billing.

**Reset**: at midnight America/Los_Angeles (Pacific time), the boundary on which Gemini's
per-day quotas reset, so one counter day matches one provider day. Keys expire after two days.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Literal

from redis.asyncio import Redis

from app.ai.client import AiUnavailable
from app.core.config import Settings
from app.core.errors import AppError
from app.core.redis import RedisClient

Kind = Literal["generation", "embedding", "document_pages"]
KEY_SECONDS = 2 * 86_400


def _nth_sunday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


def pacific_offset(at: datetime) -> timedelta:
    """UTC offset of America/Los_Angeles at ``at`` (US rules since 2007: daylight time from
    the second Sunday of March, 02:00 PST, to the first Sunday of November, 02:00 PDT). Computed
    here because Windows has no system time-zone database and no extra package is added."""
    utc = at.astimezone(UTC)
    start = datetime.combine(_nth_sunday(utc.year, 3, 2), datetime.min.time(), UTC) + timedelta(
        hours=10
    )  # 02:00 PST = 10:00 UTC
    end = datetime.combine(_nth_sunday(utc.year, 11, 1), datetime.min.time(), UTC) + timedelta(
        hours=9
    )  # 02:00 PDT = 09:00 UTC
    return timedelta(hours=-7) if start <= utc < end else timedelta(hours=-8)


def quota_day(now: datetime | None = None) -> str:
    """The counter day: the calendar date in Pacific time (resets at midnight Pacific)."""
    at = (now or datetime.now(UTC)).astimezone(UTC)
    return (at + pacific_offset(at)).date().isoformat()


def effective_limit(settings: Settings, kind: Kind) -> int:
    app_limit = {
        "generation": settings.ai_daily_generation_ceiling,
        "embedding": settings.ai_daily_embedding_ceiling,
        "document_pages": settings.ai_daily_document_page_ceiling,
    }[kind]
    provider = {
        "generation": settings.gemini_free_daily_generation_limit,
        "embedding": settings.gemini_free_daily_embedding_limit,
        "document_pages": None,  # pages are read locally (OCR); their embeddings count above
    }[kind]
    return app_limit if provider is None else min(app_limit, provider)


class DailyQuota:
    def __init__(self, redis: RedisClient, settings: Settings) -> None:
        self._redis = redis
        self._settings = settings

    async def consume(self, kind: Kind, amount: int = 1, *, now: datetime | None = None) -> None:
        """Take ``amount`` units for one attempt, or raise ``AiUnavailable`` (nothing taken)."""
        limit = effective_limit(self._settings, kind)
        key = f"cx:quota:{kind}:{quota_day(now)}"

        async def take(r: Redis) -> bool:
            pipe = r.pipeline()
            pipe.incrby(key, amount)
            pipe.expire(key, KEY_SECONDS)
            total, _ = await pipe.execute()
            if int(total) > limit:
                await r.decrby(key, amount)
                return False
            return True

        try:
            allowed = await self._redis.run(take)
        except AppError:
            raise AiUnavailable("the daily ceiling cannot be checked") from None
        if not allowed:
            raise AiUnavailable(f"daily {kind} ceiling reached")

    async def used(self, kind: Kind, *, now: datetime | None = None) -> int:
        key = f"cx:quota:{kind}:{quota_day(now)}"

        async def read(r: Redis) -> int:
            return int(await r.get(key) or 0)

        return await self._redis.run(read)
