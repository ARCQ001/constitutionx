"""The write limits against a real Redis — spec v3.4 §9.6, ADR 0014; REQ-API-010/011.

Progress writes: 120 per minute and 1,000 per hour per user. Quiz attempts: 20 per
minute and 120 per hour per user. Both windows are exercised at their real sizes with an
injected application clock, on the suite's own Redis database.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from tests.conftest import PLACEHOLDER_DSN
from tests.database.conftest import settings_for

T0 = 1_700_000_000_000


@dataclass
class Clock:
    now_ms: int = T0

    def __call__(self) -> int:
        return self.now_ms

    def at(self, seconds: float) -> None:
        self.now_ms = T0 + round(seconds * 1000)


@pytest.fixture
async def limiter(owned_redis: SecretStr) -> AsyncIterator[tuple[RateLimiter, Clock]]:
    settings = settings_for(PLACEHOLDER_DSN, owned_redis)
    client, clock = RedisClient(settings), Clock()
    yield RateLimiter(settings, client, clock=clock), clock
    await client.close()


Check = Callable[[uuid.UUID], Awaitable[None]]


async def _allowed(check: Check, user: uuid.UUID) -> bool:
    try:
        await check(user)
    except AppError as error:
        assert error.code is ErrorCode.RATE_LIMITED
        assert int(error.headers["Retry-After"]) >= 1
        return False
    return True


async def _burst(check: Check, user: uuid.UUID, count: int) -> list[bool]:
    return [await _allowed(check, user) for _ in range(count)]


@pytest.mark.parametrize(
    ("name", "per_minute", "per_hour"),
    [("check_progress_write", 120, 1_000), ("check_quiz_attempt", 20, 120)],
)
async def test_the_minute_window_then_the_hour_window(
    limiter: tuple[RateLimiter, Clock], name: str, per_minute: int, per_hour: int
) -> None:
    rate_limiter, clock = limiter
    check: Check = getattr(rate_limiter, name)
    user = uuid.uuid4()

    assert await _burst(check, user, per_minute + 1) == [True] * per_minute + [False]

    allowed, second = per_minute, 0
    while allowed < per_hour:  # a fresh minute at a time, until the hour is used up
        second += 61
        clock.at(second)
        expected = min(per_minute, per_hour - allowed)
        results = await _burst(check, user, per_minute)
        assert results == [True] * expected + [False] * (per_minute - expected)
        allowed += expected
    assert allowed == per_hour
    clock.at(second + 61)
    assert not await _allowed(check, user)  # a fresh minute, but the hour is full
    clock.at(3_601)  # the first minute's requests have left the hour
    assert await _allowed(check, user)


@pytest.mark.parametrize(
    ("name", "per_minute"), [("check_progress_write", 120), ("check_quiz_attempt", 20)]
)
async def test_users_are_counted_separately(
    limiter: tuple[RateLimiter, Clock], name: str, per_minute: int
) -> None:
    rate_limiter, _ = limiter
    check: Check = getattr(rate_limiter, name)
    one, two = uuid.uuid4(), uuid.uuid4()

    await _burst(check, one, per_minute)

    assert not await _allowed(check, one)
    assert await _allowed(check, two)


async def test_the_two_write_groups_do_not_share_counts(limiter: tuple[RateLimiter, Clock]) -> None:
    rate_limiter, _ = limiter
    user = uuid.uuid4()

    await _burst(rate_limiter.check_quiz_attempt, user, 20)

    assert not await _allowed(rate_limiter.check_quiz_attempt, user)
    assert await _allowed(rate_limiter.check_progress_write, user)
    assert await _allowed(rate_limiter.check_content_read, user)
