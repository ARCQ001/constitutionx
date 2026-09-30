"""The rate limiter on a real Redis — §9.6 (REQ-API-010), REQ-API-011; ADR 0011
(D1, D16, D18, B12); Stage 4 S4-D3, S4-D4, S4-D9, S4-D10 and C2.

Runs against the suite's own logical database (``TEST_REDIS_URL``, database
15), emptied around each test. The application clock is injected at a real
epoch-millisecond magnitude, so every window boundary is exact.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import pytest
from pydantic import SecretStr
from redis import Redis as SyncRedis
from starlette.requests import Request

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import HashPurpose, IdentifierHasher
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from app.core.request_context import RateLimitHeaders
from app.core.tokens import TokenClaims, TokenType
from tests.conftest import PLACEHOLDER_DSN, REDIS_OWNERSHIP_MARKER, SilentServer, rejected_redis_url
from tests.database.conftest import settings_for

T0 = 1_700_000_000_000  # the injected clock's origin, in epoch milliseconds
IP = "203.0.113.9"
EMAIL = "reader@example.org"
REFUSED_URL = "redis://127.0.0.1:9/15"


@dataclass
class Clock:
    now_ms: int = T0

    def __call__(self) -> int:
        return self.now_ms

    def at(self, seconds: float) -> None:
        self.now_ms = T0 + round(seconds * 1000)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def clients() -> AsyncIterator[list[RedisClient]]:
    built: list[RedisClient] = []
    yield built
    for client in built:
        await client.close()


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[RateLimitHeaders]:
    """The decisions a check hands to the response headers, captured."""
    seen: list[RateLimitHeaders] = []
    monkeypatch.setattr("app.core.rate_limit.record_rate_limit", seen.append)
    return seen


LimiterFactory = Callable[..., RateLimiter]


@pytest.fixture
def limiter_for(clients: list[RedisClient], clock: Clock) -> LimiterFactory:
    def build(url: str | SecretStr, *, enabled: bool = True) -> RateLimiter:
        settings = settings_for(PLACEHOLDER_DSN, url)
        if not enabled:
            settings = settings.model_copy(update={"rate_limit_enabled": False})
        client = RedisClient(settings)
        clients.append(client)
        return RateLimiter(settings, client, clock=clock)

    return build


def _request(host: str = IP) -> Request:
    return Request(
        {"type": "http", "method": "POST", "path": "/", "headers": [], "client": (host, 1)}
    )


def _refresh_claims(sub: uuid.UUID) -> TokenClaims:
    return TokenClaims(sub=sub, jti=uuid.uuid4(), iat=1, exp=2, type=TokenType.REFRESH)


async def _allowed(check: Awaitable[None]) -> bool:
    try:
        await check
    except AppError as exc:
        if exc.code is not ErrorCode.RATE_LIMITED:
            raise
        return False
    return True


async def _refusal(check: Awaitable[None]) -> AppError:
    with pytest.raises(AppError) as caught:
        await check
    return caught.value


def _login_key(settings: Settings, window_s: int, ip: str = IP, email: str = EMAIL) -> str:
    digest = IdentifierHasher(settings).digest(HashPurpose.RL_LOGIN, f"{ip}\x00{email}")
    return f"cx:rl:{{login:{digest}}}:{window_s}"


def _inspect(url: SecretStr) -> SyncRedis:
    return SyncRedis.from_url(url.get_secret_value(), socket_timeout=2)


# ------------------------------------------------------------- windows


async def test_the_sixth_login_in_a_minute_is_refused(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    limiter = limiter_for(owned_redis)

    results = [await _allowed(limiter.check_login(_request(), EMAIL)) for _ in range(6)]

    assert results == [True] * 5 + [False]
    refusal = await _refusal(limiter.check_login(_request(), EMAIL))
    assert refusal.code is ErrorCode.RATE_LIMITED
    assert refusal.headers == {"Retry-After": "60"}


async def test_an_entry_exactly_one_window_old_no_longer_counts(
    owned_redis: SecretStr, limiter_for: LimiterFactory, clock: Clock
) -> None:
    limiter = limiter_for(owned_redis)
    for _ in range(5):
        await limiter.check_login(_request(), EMAIL)

    clock.at(59.999)
    assert not await _allowed(limiter.check_login(_request(), EMAIL))
    clock.at(60)
    assert await _allowed(limiter.check_login(_request(), EMAIL))


async def test_refused_requests_do_not_extend_the_lockout(
    owned_redis: SecretStr, limiter_for: LimiterFactory, clock: Clock
) -> None:
    limiter = limiter_for(owned_redis)
    for _ in range(5):
        await limiter.check_login(_request(), EMAIL)

    for second in (10, 20, 30, 40, 50, 59.9):
        clock.at(second)
        assert not await _allowed(limiter.check_login(_request(), EMAIL))

    settings = settings_for(PLACEHOLDER_DSN, owned_redis)
    with _inspect(owned_redis) as redis:
        assert redis.zcard(_login_key(settings, 60)) == 5  # refusals were not recorded
    clock.at(60)
    assert await _allowed(limiter.check_login(_request(), EMAIL))


async def test_the_hourly_login_limit_holds_across_minute_windows(
    owned_redis: SecretStr,
    limiter_for: LimiterFactory,
    clock: Clock,
    recorded: list[RateLimitHeaders],
) -> None:
    limiter = limiter_for(owned_redis)
    for minute in range(4):
        clock.at(minute * 60)
        assert [await _allowed(limiter.check_login(_request(), EMAIL)) for _ in range(5)] == [
            True
        ] * 5

    clock.at(240)  # the minute window is empty; the hour window holds 20
    refusal = await _refusal(limiter.check_login(_request(), EMAIL))

    assert refusal.headers == {"Retry-After": "3360"}
    assert recorded[-1] == RateLimitHeaders(limit=20, remaining=0, reset_seconds=3_360)
    clock.at(3_600)  # the five requests made at 0 s have left the hour
    assert await _allowed(limiter.check_login(_request(), EMAIL))


async def test_register_allows_3_an_hour_and_refresh_30(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    limiter = limiter_for(owned_redis)
    claims = _refresh_claims(uuid.uuid4())

    register = [await _allowed(limiter.check_register(_request())) for _ in range(4)]
    refresh = [await _allowed(limiter.check_refresh(claims)) for _ in range(31)]

    assert register == [True] * 3 + [False]
    assert refresh == [True] * 30 + [False]


async def test_subjects_are_independent(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    limiter = limiter_for(owned_redis)
    for _ in range(5):
        await limiter.check_login(_request(), EMAIL)

    assert not await _allowed(limiter.check_login(_request(), EMAIL.upper()))  # same account
    assert await _allowed(limiter.check_login(_request(), "other@example.org"))
    assert await _allowed(limiter.check_login(_request("198.51.100.7"), EMAIL))
    assert await _allowed(limiter.check_register(_request()))
    assert await _allowed(limiter.check_refresh(_refresh_claims(uuid.uuid4())))


# ------------------------------------------------- keys, entries and expiry


async def test_keys_entries_and_expiry_are_as_designed(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    await limiter_for(owned_redis).check_login(_request(), EMAIL)

    settings = settings_for(PLACEHOLDER_DSN, owned_redis)
    minute, hour = _login_key(settings, 60), _login_key(settings, 3_600)
    with _inspect(owned_redis) as redis:
        keys = {key.decode() for key in redis.keys("*")} - {REDIS_OWNERSHIP_MARKER}
        assert keys == {minute, hour}
        assert 59_000 < redis.pttl(minute) <= 60_000
        assert 3_599_000 < redis.pttl(hour) <= 3_600_000
        for key in keys:
            ((member, score),) = redis.zrange(key, 0, -1, withscores=True)
            assert re.fullmatch(rf"{T0}:[0-9a-f]{{16}}", member.decode())  # S4-D10
            assert score == T0
    for raw in (IP, EMAIL, "reader", "example"):
        assert not any(raw in key for key in keys)


# ------------------------------------------------ headers end to end (C2)

_C2 = {
    "first-login": ("login", [0], RateLimitHeaders(5, 4, 60)),
    "first-register": ("register", [0], RateLimitHeaders(3, 2, 3_600)),
    "first-refresh": ("refresh", [0], RateLimitHeaders(30, 29, 3_600)),
    "third-login-at-20s": ("login", [0, 10, 20], RateLimitHeaders(5, 2, 40)),
    "second-login-at-59.2s": ("login", [0, 59.2], RateLimitHeaders(5, 3, 1)),
    "login-at-60s": ("login", [0, 60], RateLimitHeaders(5, 4, 60)),
}


@pytest.mark.parametrize(("group", "seconds", "expected"), _C2.values(), ids=_C2)
async def test_reset_end_to_end(
    owned_redis: SecretStr,
    limiter_for: LimiterFactory,
    clock: Clock,
    recorded: list[RateLimitHeaders],
    group: str,
    seconds: list[float],
    expected: RateLimitHeaders,
) -> None:
    limiter = limiter_for(owned_redis)
    claims = _refresh_claims(uuid.uuid4())
    checks: dict[str, Callable[[], Awaitable[None]]] = {
        "login": lambda: limiter.check_login(_request(), EMAIL),
        "register": lambda: limiter.check_register(_request()),
        "refresh": lambda: limiter.check_refresh(claims),
    }

    for second in seconds:
        clock.at(second)
        await checks[group]()

    assert recorded[-1] == expected


async def test_retry_after_waits_for_the_entry_that_frees_a_slot(
    owned_redis: SecretStr, limiter_for: LimiterFactory, clock: Clock
) -> None:
    """Seven entries against a limit of five: the third oldest must leave first."""
    minute = _login_key(settings_for(PLACEHOLDER_DSN, owned_redis), 60)
    with _inspect(owned_redis) as redis:
        redis.zadd(minute, {f"seed-{i}": T0 + i * 1000 for i in range(7)})
    clock.at(10)

    refusal = await _refusal(limiter_for(owned_redis).check_login(_request(), EMAIL))

    assert refusal.headers == {"Retry-After": "52"}  # entry at 2 s leaves at 62 s


# -------------------------------------------------------------- concurrency


async def test_50_simultaneous_logins_allow_exactly_5(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    limiter = limiter_for(owned_redis)

    results = await asyncio.gather(
        *(_allowed(limiter.check_login(_request(), EMAIL)) for _ in range(50))
    )

    assert results.count(True) == 5
    with _inspect(owned_redis) as redis:
        assert redis.zcard(_login_key(settings_for(PLACEHOLDER_DSN, owned_redis), 60)) == 5


async def test_two_clients_share_the_same_counts(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    """Two connection pools stand in for two workers."""
    first, second = limiter_for(owned_redis), limiter_for(owned_redis)

    together = await asyncio.gather(
        *(_allowed((first if i % 2 else second).check_login(_request(), EMAIL)) for i in range(50))
    )
    assert together.count(True) == 5

    other = "second@example.org"
    sequence = [await _allowed(first.check_login(_request(), other)) for _ in range(3)]
    sequence += [await _allowed(second.check_login(_request(), other)) for _ in range(3)]
    assert sequence == [True] * 5 + [False]


# ----------------------------------------------------- failing closed (B12)


async def _assert_unavailable(limiter: RateLimiter) -> None:
    refusal = await _refusal(limiter.check_login(_request(), EMAIL))
    assert refusal.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_a_refused_connection_fails_closed(limiter_for: LimiterFactory) -> None:
    await _assert_unavailable(limiter_for(REFUSED_URL))


async def test_rejected_credentials_fail_closed(
    test_redis_url: SecretStr, limiter_for: LimiterFactory
) -> None:
    await _assert_unavailable(limiter_for(rejected_redis_url(test_redis_url)[0]))


async def test_a_silent_server_fails_closed_without_retrying(
    silent_server: SilentServer, limiter_for: LimiterFactory
) -> None:
    await _assert_unavailable(limiter_for(f"redis://127.0.0.1:{silent_server.port}/15"))

    assert len(silent_server.accepted) == 1


async def test_a_script_error_fails_closed(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    """A key of the wrong type makes the script's first call fail (WRONGTYPE)."""
    with _inspect(owned_redis) as redis:
        redis.set(_login_key(settings_for(PLACEHOLDER_DSN, owned_redis), 60), "x", px=5_000)

    await _assert_unavailable(limiter_for(owned_redis))


async def test_there_is_no_local_fallback(
    owned_redis: SecretStr, limiter_for: LimiterFactory
) -> None:
    """Failed checks are neither counted nor waved through; Redis alone decides."""
    healthy, broken = limiter_for(owned_redis), limiter_for(REFUSED_URL)

    first = [await _allowed(healthy.check_login(_request(), EMAIL)) for _ in range(3)]
    for _ in range(3):
        await _assert_unavailable(broken)
    rest = [await _allowed(healthy.check_login(_request(), EMAIL)) for _ in range(3)]

    assert first + rest == [True] * 5 + [False]


async def test_disabled_mode_never_touches_redis(
    silent_server: SilentServer, limiter_for: LimiterFactory
) -> None:
    for url in (REFUSED_URL, f"redis://127.0.0.1:{silent_server.port}/15"):
        limiter = limiter_for(url, enabled=False)
        for _ in range(10):
            await limiter.check_login(_request(), EMAIL)
            await limiter.check_register(_request())

    assert silent_server.accepted == []
