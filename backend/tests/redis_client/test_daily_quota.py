"""Global daily AI ceilings on a real Redis — REQ-COST-003 (owner approval 2026-10-19).

Runs against the suite's own logical database (``TEST_REDIS_URL``, database 15), emptied
around each test. Proves: the lower of the app ceiling and a configured provider limit
applies; every outbound attempt (a retry included) is counted before it is sent; concurrent
callers sharing one Redis cannot overshoot; refusal undoes its increment; the day turns at
midnight Pacific time; a Redis outage refuses (fails closed).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from google.genai import errors as genai_errors
from google.genai.models import AsyncModels
from pydantic import SecretStr

from app.ai.client import AiUnavailable, GeminiClient
from app.ai.quota import DailyQuota, effective_limit, quota_day
from app.core.config import Settings
from app.core.redis import RedisClient
from tests.conftest import PLACEHOLDER_DSN
from tests.database.conftest import settings_for

NOON_UTC = datetime(2026, 10, 19, 12, 0, tzinfo=UTC)


@pytest.fixture
async def setup(owned_redis: SecretStr) -> AsyncIterator[tuple[Settings, RedisClient]]:
    settings = settings_for(PLACEHOLDER_DSN, owned_redis).model_copy(
        update={
            "ai_daily_generation_ceiling": 5,
            "ai_daily_embedding_ceiling": 50,
            "gemini_free_daily_embedding_limit": 3,
        }
    )
    client = RedisClient(settings)
    yield settings, client
    await client.close()


def test_the_lower_limit_applies(setup: tuple[Settings, RedisClient]) -> None:
    settings, _ = setup
    assert effective_limit(settings, "generation") == 5  # no provider limit configured
    assert effective_limit(settings, "embedding") == 3  # provider 3 < app 50
    assert effective_limit(settings, "document_pages") == 1000


def test_the_day_turns_at_midnight_pacific() -> None:
    # 06:59 UTC on 19 Oct is 23:59 PDT on 18 Oct; 07:00 UTC is midnight PDT.
    assert quota_day(datetime(2026, 10, 19, 6, 59, tzinfo=UTC)) == "2026-10-18"
    assert quota_day(datetime(2026, 10, 19, 7, 0, tzinfo=UTC)) == "2026-10-19"
    # Winter (PST, UTC-8): 07:59 UTC on 15 Dec is still 14 Dec.
    assert quota_day(datetime(2026, 12, 15, 7, 59, tzinfo=UTC)) == "2026-12-14"
    assert quota_day(datetime(2026, 12, 15, 8, 0, tzinfo=UTC)) == "2026-12-15"


async def test_concurrent_attempts_never_overshoot(setup: tuple[Settings, RedisClient]) -> None:
    settings, client = setup
    quotas = [DailyQuota(client, settings) for _ in range(3)]  # three "processes", one Redis

    async def attempt(q: DailyQuota) -> bool:
        try:
            await q.consume("generation", now=NOON_UTC)
        except AiUnavailable:
            return False
        return True

    results = await asyncio.gather(*(attempt(quotas[i % 3]) for i in range(20)))
    assert sum(results) == 5
    assert await quotas[0].used("generation", now=NOON_UTC) == 5  # refusals undone
    with pytest.raises(AiUnavailable):
        await quotas[1].consume("document_pages", 1001, now=NOON_UTC)
    await quotas[1].consume("document_pages", 1000, now=NOON_UTC)


async def test_a_redis_outage_refuses(owned_redis: SecretStr) -> None:
    settings = settings_for(PLACEHOLDER_DSN, SecretStr("redis://127.0.0.1:9/15"))
    client = RedisClient(settings)
    try:
        with pytest.raises(AiUnavailable):
            await DailyQuota(client, settings).consume("generation")
    finally:
        await client.close()


class _Busy:
    """Stands in for ``AsyncModels.generate_content``: always a transient 503."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, *_: Any, **__: Any) -> Any:
        self.calls += 1
        raise genai_errors.APIError(503, {"error": {"message": "busy"}})


async def test_a_retry_is_a_counted_attempt(
    setup: tuple[Settings, RedisClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, client = setup
    settings = settings.model_copy(update={"gemini_api_key": SecretStr("placeholder-not-a-key")})
    quota = DailyQuota(client, settings)
    gemini = GeminiClient(settings, quota)
    models = _Busy()
    monkeypatch.setattr(AsyncModels, "generate_content", models)
    monkeypatch.setattr("app.ai.client.RETRY_DELAY_SECONDS", 0)
    from pydantic import BaseModel

    class Out(BaseModel):
        x: int

    with pytest.raises(AiUnavailable):
        await gemini.generate_json(system="s", content="c", schema=Out)
    assert models.calls == 2  # one retry on 503
    assert await quota.used("generation") == 2  # both attempts counted
