"""Rate-limit rules without Redis — §9.6 (REQ-API-010); ADR 0011 (D1, D2, C6);
Stage 4 S4-D3 to S4-D5, S4-D8, S4-D10 and correction C2; ADR 0012 (content reads).

The header arithmetic is the pure ``decide`` function the limiter itself uses.
Subjects, keys and script arguments are observed through a test double that
stands in for Redis and returns a canned reply; the real script is exercised in
``tests/redis_client/``.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, cast

import pytest
from redis.asyncio import Redis
from starlette.requests import Request

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import HashPurpose, IdentifierHasher
from app.core.rate_limit import (
    _SCRIPT,
    AI_DOCUMENT,
    AI_TEACHER,
    CONTENT_READ,
    LOGIN,
    PROGRESS_WRITE,
    QUIZ_ATTEMPT,
    REFRESH,
    REGISTER,
    ROLE_PLAY_DECISION,
    UNKNOWN_PEER,
    RateLimiter,
    Window,
    WindowCount,
    _parse,
    client_ip,
    decide,
)
from app.core.redis import RedisClient
from app.core.tokens import TokenClaims, TokenType

IP = "203.0.113.9"
EMAIL = "reader@example.org"
MINUTE, HOUR = LOGIN.windows


def _request(host: str | None = IP, headers: dict[str, str] | None = None) -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
            "client": None if host is None else (host, 50_000),
        }
    )


def _claims(token_type: TokenType) -> TokenClaims:
    return TokenClaims(sub=uuid.uuid4(), jti=uuid.uuid4(), iat=1_000, exp=2_000, type=token_type)


# ------------------------------------------------------------ the groups


def test_the_groups_are_exactly_section_9_6() -> None:
    assert (LOGIN.name, LOGIN.purpose, LOGIN.windows) == (
        "login",
        HashPurpose.RL_LOGIN,
        (Window(5, 60), Window(20, 3_600)),
    )
    assert (REGISTER.name, REGISTER.purpose, REGISTER.windows) == (
        "register",
        HashPurpose.RL_REGISTER,
        (Window(3, 3_600),),
    )
    assert (REFRESH.name, REFRESH.purpose, REFRESH.windows) == (
        "refresh",
        HashPurpose.RL_REFRESH,
        (Window(30, 3_600),),
    )
    assert (CONTENT_READ.name, CONTENT_READ.purpose, CONTENT_READ.windows) == (
        "content_read",
        HashPurpose.RL_CONTENT_READ,
        (Window(300, 60),),
    )
    # Spec v3.4 §9.6 (ADR 0014): the two write groups.
    assert (PROGRESS_WRITE.name, PROGRESS_WRITE.purpose, PROGRESS_WRITE.windows) == (
        "progress_write",
        HashPurpose.RL_PROGRESS_WRITE,
        (Window(120, 60), Window(1_000, 3_600)),
    )
    assert (QUIZ_ATTEMPT.name, QUIZ_ATTEMPT.purpose, QUIZ_ATTEMPT.windows) == (
        "quiz_attempt",
        HashPurpose.RL_QUIZ_ATTEMPT,
        (Window(20, 60), Window(120, 3_600)),
    )


# ------------------------------------------- Reset after a first request (C2)


def _count(
    window: Window, count: int, oldest_ms: int | None, frees_ms: int | None = None
) -> WindowCount:
    return WindowCount(window=window, count=count, oldest_ms=oldest_ms, frees_ms=frees_ms)


_C2 = {
    "first-login": ([_count(MINUTE, 1, 0), _count(HOUR, 1, 0)], 0, (5, 4, 60)),
    "first-register": ([_count(REGISTER.windows[0], 1, 0)], 0, (3, 2, 3_600)),
    "first-refresh": ([_count(REFRESH.windows[0], 1, 0)], 0, (30, 29, 3_600)),
    # Requests at 0 s, 10 s and 20 s, evaluated at the third.
    "third-login-at-20s": ([_count(MINUTE, 3, 0), _count(HOUR, 3, 0)], 20_000, (5, 2, 40)),
    # Oldest at 0 and now 59.2 s: the 0.8 s left rounds up.
    "rounds-up-to-1": ([_count(MINUTE, 1, 0), _count(HOUR, 1, 0)], 59_200, (5, 4, 1)),
    # One request at 0 s has just left the minute window; this one is its oldest.
    "login-at-60s": ([_count(MINUTE, 1, 60_000), _count(HOUR, 2, 0)], 60_000, (5, 4, 60)),
}


@pytest.mark.parametrize(("counts", "now_ms", "expected"), _C2.values(), ids=_C2)
def test_reset_follows_the_binding_windows_oldest_request(
    counts: list[WindowCount], now_ms: int, expected: tuple[int, int, int]
) -> None:
    decision = decide(counts, now_ms, allowed=True)

    headers = decision.headers
    assert (headers.limit, headers.remaining, headers.reset_seconds) == expected
    assert decision.allowed
    assert decision.retry_after is None


# ------------------------------------------------ binding window (S4-D3)


def test_the_window_with_fewest_left_binds() -> None:
    headers = decide([_count(MINUTE, 4, 0), _count(HOUR, 4, 0)], 1_000, allowed=True).headers

    assert (headers.limit, headers.remaining) == (5, 1)  # minute: 1 left; hour: 16


def test_a_tie_binds_the_longer_window() -> None:
    # Minute 2/5 and hour 17/20: three left in each.
    headers = decide([_count(MINUTE, 2, 50_000), _count(HOUR, 17, 0)], 60_000, allowed=True).headers

    assert (headers.limit, headers.remaining, headers.reset_seconds) == (20, 3, 3_540)


def test_an_empty_binding_window_resets_in_one_full_window() -> None:
    headers = decide([_count(Window(3, 90), 0, None)], 5_000, allowed=True).headers

    assert (headers.remaining, headers.reset_seconds) == (3, 90)


# ------------------------------------------------ Retry-After (S4-D3)


def test_a_refusal_waits_for_the_full_window_to_free_a_slot() -> None:
    decision = decide(
        [_count(MINUTE, 5, 10_000, frees_ms=10_000), _count(HOUR, 5, 10_000)],
        30_000,
        allowed=False,
    )

    assert not decision.allowed
    headers = decision.headers
    assert (headers.limit, headers.remaining, headers.reset_seconds) == (5, 0, 40)
    assert decision.retry_after == 40


def test_retry_after_is_the_longest_wait_among_full_windows() -> None:
    # Both full: the hour window binds on the tie and its wait is the longer.
    decision = decide(
        [_count(MINUTE, 5, 200_000, frees_ms=200_000), _count(HOUR, 20, 0, frees_ms=0)],
        240_000,
        allowed=False,
    )

    assert (decision.headers.limit, decision.headers.remaining) == (20, 0)
    assert decision.headers.reset_seconds == 3_360
    assert decision.retry_after == 3_360


@pytest.mark.parametrize(
    ("frees_ms", "now_ms", "expected"),
    [(0, 59_001, 1), (0, 59_999, 1), (0, 60_000, 1), (0, 58_999, 2), (0, 0, 60)],
    ids=["0.999s-up", "1ms-up", "none-left-is-1", "1.001s-up", "a-whole-window"],
)
def test_retry_after_rounds_up_and_is_at_least_1(frees_ms: int, now_ms: int, expected: int) -> None:
    decision = decide([_count(MINUTE, 5, frees_ms, frees_ms=frees_ms)], now_ms, allowed=False)

    assert decision.retry_after == expected


# ------------------------------------------------------- the script's reply


def test_the_reply_is_one_triple_per_window() -> None:
    allowed, counts = _parse([1, 1, 7_000, 0, 1, 7_000, 0], LOGIN.windows)

    assert allowed
    assert counts == [_count(MINUTE, 1, 7_000), _count(HOUR, 1, 7_000)]


def test_a_refused_reply_marks_only_the_full_windows() -> None:
    allowed, counts = _parse([0, 5, 1_000, 1_000, 5, 1_000, 0], LOGIN.windows)

    assert not allowed
    assert counts == [_count(MINUTE, 5, 1_000, 1_000), _count(HOUR, 5, 1_000)]


def test_an_empty_window_has_no_oldest_entry() -> None:
    _, counts = _parse([1, 0, 0, 0], (Window(3, 60),))

    assert counts == [_count(Window(3, 60), 0, None)]


def test_a_reply_of_the_wrong_shape_is_refused() -> None:
    with pytest.raises(ValueError):
        _parse([1, 1, 0, 0], LOGIN.windows)


# ----------------------------------------------------- client IP (S4-D5)

_PEERS = {
    "ipv4": (IP, IP),
    "ipv4-mapped": (f"::ffff:{IP}", IP),
    "ipv6": ("2001:db8::1", "2001:db8::1"),
    "ipv6-canonical": ("2001:DB8:0:0:0:0:0:1", "2001:db8::1"),
    "no-peer": (None, UNKNOWN_PEER),
    "empty-host": ("", UNKNOWN_PEER),
    "not-an-ip": ("testclient", "testclient"),
}


@pytest.mark.parametrize(("host", "expected"), _PEERS.values(), ids=_PEERS)
def test_the_client_ip_is_the_normalised_socket_peer(host: str | None, expected: str) -> None:
    assert client_ip(_request(host)) == expected


def test_forwarding_headers_are_ignored() -> None:
    spoofed = {
        "X-Forwarded-For": "198.51.100.1",
        "X-Real-IP": "198.51.100.2",
        "Forwarded": "for=198.51.100.3",
    }

    assert client_ip(_request(IP, spoofed)) == IP
    assert client_ip(_request(None, spoofed)) == UNKNOWN_PEER


# ------------------------------- subjects, keys and arguments (test double)


class _Script:
    def __init__(self, driver: _Driver) -> None:
        self._driver = driver

    async def __call__(self, keys: list[str], args: list[int | str]) -> list[int]:
        self._driver.calls.append((keys, args))
        return self._driver.reply


class _Driver:
    """Stands in for the driver: records each script call, answers ``reply``."""

    def __init__(self, reply: list[int]) -> None:
        self.reply = reply
        self.calls: list[tuple[list[str], list[int | str]]] = []
        self.scripts: set[str] = set()

    def register_script(self, script: str) -> _Script:
        self.scripts.add(script)
        return _Script(self)


class _RecordingRedis(RedisClient):
    def __init__(self, settings: Settings, reply: list[int]) -> None:
        super().__init__(settings)  # lazy: never connects
        self.driver = _Driver(reply)

    async def run[T](self, operation: Callable[[Redis], Awaitable[T]]) -> T:
        return await operation(cast(Redis, self.driver))


_ALLOWED_LOGIN = [1, 1, 0, 0, 1, 0, 0]
_ALLOWED_ONE_WINDOW = [1, 1, 0, 0]
NOW_MS = 1_700_000_000_123


def _limiter(settings: Settings, reply: list[int]) -> tuple[RateLimiter, _Driver]:
    redis = _RecordingRedis(settings, reply)
    return RateLimiter(settings, redis, clock=lambda: NOW_MS), redis.driver


def _keys(group: str, digest: str, *seconds: int) -> list[str]:
    return [f"cx:rl:{{{group}:{digest}}}:{s}" for s in seconds]


async def test_login_keys_hash_ip_and_casefolded_email(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_LOGIN)
    digest = IdentifierHasher(settings).digest(HashPurpose.RL_LOGIN, f"{IP}\x00{EMAIL}")

    await limiter.check_login(_request(), EMAIL)

    ((keys, args),) = driver.calls
    assert keys == _keys("login", digest, 60, 3_600)
    assert args[0] == NOW_MS
    assert re.fullmatch(rf"{NOW_MS}:[0-9a-f]{{16}}", str(args[1]))  # S4-D10
    assert args[2:] == [5, 60_000, 20, 3_600_000]
    assert driver.scripts == {_SCRIPT}  # one script, through register_script (S4-D9)


@pytest.mark.parametrize(
    ("first", "second"),
    [("A@X.IN", "a@x.in"), ("Reader@Example.ORG", EMAIL), ("STRASSE@x.in", "straße@x.in")],
    ids=["upper-case", "mixed-case", "casefold-sharp-s"],
)
async def test_casefolded_emails_share_a_bucket(
    settings: Settings, first: str, second: str
) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_LOGIN)

    await limiter.check_login(_request(), first)
    await limiter.check_login(_request(), second)

    assert driver.calls[0][0] == driver.calls[1][0]


async def test_register_keys_hash_the_ip_only(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_ONE_WINDOW)
    digest = IdentifierHasher(settings).digest(HashPurpose.RL_REGISTER, IP)

    await limiter.check_register(_request(f"::ffff:{IP}", {"X-Forwarded-For": "198.51.100.1"}))

    ((keys, args),) = driver.calls
    assert keys == _keys("register", digest, 3_600)
    assert args[2:] == [3, 3_600_000]


async def test_refresh_keys_hash_the_verified_sub(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_ONE_WINDOW)
    claims = _claims(TokenType.REFRESH)
    digest = IdentifierHasher(settings).digest(HashPurpose.RL_REFRESH, str(claims.sub))

    await limiter.check_refresh(claims)

    ((keys, args),) = driver.calls
    assert keys == _keys("refresh", digest, 3_600)
    assert args[2:] == [30, 3_600_000]


async def test_content_read_keys_hash_the_user_id(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_ONE_WINDOW)
    user_id = uuid.uuid4()
    digest = IdentifierHasher(settings).digest(HashPurpose.RL_CONTENT_READ, str(user_id))

    await limiter.check_content_read(user_id)

    ((keys, args),) = driver.calls
    assert keys == _keys("content_read", digest, 60)
    assert args[2:] == [300, 60_000]


async def test_refresh_refuses_access_claims(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_ONE_WINDOW)

    with pytest.raises(ValueError, match="refresh-token claims"):
        await limiter.check_refresh(_claims(TokenType.ACCESS))

    assert driver.calls == []


async def test_no_raw_identifier_reaches_redis(settings: Settings) -> None:
    login, login_driver = _limiter(settings, _ALLOWED_LOGIN)
    single, single_driver = _limiter(settings, _ALLOWED_ONE_WINDOW)
    claims = _claims(TokenType.REFRESH)
    reader = uuid.uuid4()

    await login.check_login(_request(), EMAIL)
    await single.check_register(_request())
    await single.check_refresh(claims)
    await single.check_content_read(reader)

    sent = repr(login_driver.calls + single_driver.calls)
    for raw in (IP, EMAIL, EMAIL.split("@")[0], str(claims.sub), claims.sub.hex):
        assert raw not in sent
    for raw in (str(reader), reader.hex):
        assert raw not in sent


async def test_each_request_gets_its_own_entry_id(settings: Settings) -> None:
    limiter, driver = _limiter(settings, _ALLOWED_LOGIN)

    for _ in range(3):
        await limiter.check_login(_request(), EMAIL)

    assert len({args[1] for _, args in driver.calls}) == 3


# ------------------------------------------------ refusal and disabled mode


async def test_a_refusal_is_429_with_retry_after_and_logs_the_group_only(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    limiter, _ = _limiter(settings, [0, 5, NOW_MS - 15_000, NOW_MS - 15_000, 5, NOW_MS - 15_000, 0])

    with caplog.at_level(logging.WARNING), pytest.raises(AppError) as caught:
        await limiter.check_login(_request(), EMAIL)

    assert caught.value.code is ErrorCode.RATE_LIMITED
    assert caught.value.headers == {"Retry-After": "45"}
    records = [r for r in caplog.records if r.name.startswith("app.rate_limit")]
    assert [(r.name, r.levelno, r.getMessage()) for r in records] == [
        ("app.rate_limit.login", logging.WARNING, "rate_limit_exceeded")
    ]
    logged = repr(vars(records[0]))
    for raw in (IP, EMAIL):
        assert raw not in logged


async def test_disabled_mode_never_calls_redis(settings: Settings) -> None:
    disabled = settings.model_copy(update={"rate_limit_enabled": False})
    limiter, driver = _limiter(disabled, _ALLOWED_LOGIN)

    await limiter.check_login(_request(), EMAIL)
    await limiter.check_register(_request())
    await limiter.check_refresh(_claims(TokenType.REFRESH))
    await limiter.check_content_read(uuid.uuid4())

    assert driver.calls == []


def test_the_limiter_exposes_only_the_ten_checks() -> None:
    public: dict[str, Any] = {k: v for k, v in vars(RateLimiter).items() if not k.startswith("_")}

    assert set(public) == {
        "check_login",
        "check_register",
        "check_refresh",
        "check_content_read",
        "check_progress_write",
        "check_quiz_attempt",
        "check_role_play_decision",  # ADR 0015, §9.6
        "check_ai_teacher",  # ADR 0016, §9.6
        "check_ai_document",  # ADR 0016, §9.6 v3.5
        "check_scenario",  # §9.6 Scenario Engine 15/hour
    }


def test_role_play_decisions_are_60_per_hour_per_user() -> None:
    # §9.6 "Role-play decisions | 60/hour | user".
    assert ROLE_PLAY_DECISION.windows == (Window(60, 3_600),)


def test_ai_teacher_and_document_limits_follow_section_9_6() -> None:
    assert AI_TEACHER.windows == (Window(20, 3_600), Window(200, 86_400))
    assert AI_DOCUMENT.windows == (Window(5, 86_400),)
