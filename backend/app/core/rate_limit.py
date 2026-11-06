"""Sliding-window rate limiting — §9.6 (REQ-API-010), REQ-API-011; ADR 0011
(D1, D2, D3, D18, B12, C6); Stage 4 decisions S4-D3 to S4-D5, S4-D8 to S4-D10;
ADR 0012 (the content-read group).

Six groups, counted per subject in Redis only, never in process memory, so
every worker shares the same counts:

- login: 5 per 60 s and 20 per 3,600 s, per socket-peer IP + casefolded email;
- register: 3 per 3,600 s, per socket-peer IP;
- refresh: 30 per 3,600 s, per verified refresh-token ``sub``;
- content_read: 300 per 60 s, per authenticated user (§9.6 "Content reads");
- progress_write: 120 per 60 s and 1,000 per 3,600 s, per authenticated user
  (``POST /progress/events``, spec v3.4 §9.6, ADR 0014);
- quiz_attempt: 20 per 60 s and 120 per 3,600 s, per authenticated user
  (``POST /quizzes/{id}/attempts``, spec v3.4 §9.6, ADR 0014).

A subject reaches Redis only as ``IdentifierHasher.digest(rl:<group>, ...)``, so
no raw IP, email or user id is ever stored. Each window is a sorted set
``cx:rl:{<group>:<digest>}:<window_s>`` of request entries scored by the
application clock in milliseconds; the braces keep a request's windows in one
cluster hash slot.

One Lua script per check runs atomically through ``RedisClient.run``: it drops
the entries at or before ``now - window`` and counts, and only if every window
has room records the request in each window and expires each key one window
later. A refused request is not recorded, so retrying never lengthens a
lockout. Any Redis failure is 503 (B12): no fallback, no retry, no local count.

The response headers describe the binding window: the one with the fewest
requests left, the longer on a tie (S4-D3). A refusal is 429 ``RATE_LIMITED``
with ``Retry-After`` and logs ``rate_limit_exceeded`` on the group's own logger
(``app.rate_limit.<group>``), with nothing else (S4-D8).

With ``RATE_LIMIT_ENABLED`` false (development only, D3) a check does nothing:
no Redis call and no headers (S4-D4).
"""

from __future__ import annotations

import ipaddress
import logging
import secrets
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any

from redis.asyncio import Redis
from starlette.requests import Request

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import HashPurpose, IdentifierHasher
from app.core.redis import RedisClient
from app.core.request_context import RateLimitHeaders, record_rate_limit
from app.core.tokens import TokenClaims, TokenType

#: The shared bucket of every request whose socket peer is not known (S4-D5).
UNKNOWN_PEER = "unknown"


@dataclass(frozen=True, slots=True)
class Window:
    limit: int
    seconds: int

    @property
    def ms(self) -> int:
        return self.seconds * 1000


@dataclass(frozen=True, slots=True)
class RateLimitGroup:
    name: str
    purpose: HashPurpose
    windows: tuple[Window, ...]


LOGIN = RateLimitGroup("login", HashPurpose.RL_LOGIN, (Window(5, 60), Window(20, 3_600)))
REGISTER = RateLimitGroup("register", HashPurpose.RL_REGISTER, (Window(3, 3_600),))
REFRESH = RateLimitGroup("refresh", HashPurpose.RL_REFRESH, (Window(30, 3_600),))
CONTENT_READ = RateLimitGroup("content_read", HashPurpose.RL_CONTENT_READ, (Window(300, 60),))
PROGRESS_WRITE = RateLimitGroup(
    "progress_write", HashPurpose.RL_PROGRESS_WRITE, (Window(120, 60), Window(1_000, 3_600))
)
QUIZ_ATTEMPT = RateLimitGroup(
    "quiz_attempt", HashPurpose.RL_QUIZ_ATTEMPT, (Window(20, 60), Window(120, 3_600))
)
ROLE_PLAY_DECISION = RateLimitGroup(
    "role_play_decision", HashPurpose.RL_ROLE_PLAY_DECISION, (Window(60, 3_600),)
)
AI_TEACHER = RateLimitGroup(
    "ai_teacher", HashPurpose.RL_AI_TEACHER, (Window(20, 3_600), Window(200, 86_400))
)
AI_DOCUMENT = RateLimitGroup("ai_document", HashPurpose.RL_AI_DOCUMENT, (Window(5, 86_400),))
SCENARIO = RateLimitGroup("scenario", HashPurpose.RL_SCENARIO, (Window(15, 3_600),))

# KEYS[i] is window i's sorted set. ARGV[1] is now (ms), ARGV[2] this request's
# entry id (S4-D10), and ARGV[1 + 2i], ARGV[2 + 2i] window i's limit and length
# (ms). Integers up to 1e14 pass through Lua's number formatting exactly.
# Returns {allowed, then per window: count, oldest score, freeing score}; the
# freeing score is the entry whose departure opens a slot in a full window.
_SCRIPT = """
local now = tonumber(ARGV[1])
local counts = {}
local allowed = 1
for i, key in ipairs(KEYS) do
  local limit = tonumber(ARGV[1 + 2 * i])
  local length = tonumber(ARGV[2 + 2 * i])
  redis.call('ZREMRANGEBYSCORE', key, '-inf', now - length)
  counts[i] = redis.call('ZCARD', key)
  if counts[i] >= limit then
    allowed = 0
  end
end
local reply = {allowed}
for i, key in ipairs(KEYS) do
  local limit = tonumber(ARGV[1 + 2 * i])
  local length = tonumber(ARGV[2 + 2 * i])
  if allowed == 1 then
    redis.call('ZADD', key, ARGV[1], ARGV[2])
    redis.call('PEXPIRE', key, length)
    counts[i] = counts[i] + 1
  end
  local oldest, frees = 0, 0
  if counts[i] > 0 then
    oldest = tonumber(redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')[2])
  end
  if allowed == 0 and counts[i] >= limit then
    local at = counts[i] - limit
    frees = tonumber(redis.call('ZRANGE', key, at, at, 'WITHSCORES')[2])
  end
  reply[#reply + 1] = counts[i]
  reply[#reply + 1] = oldest
  reply[#reply + 1] = frees
end
return reply
"""


@dataclass(frozen=True, slots=True)
class WindowCount:
    """One window as a check left it."""

    window: Window
    count: int  # requests counted, this one included when it was allowed
    oldest_ms: int | None  # the oldest of them; None when the window is empty
    frees_ms: int | None  # refused and full: the entry whose departure opens a slot


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    headers: RateLimitHeaders
    retry_after: int | None  # seconds; set on a refusal only


def _seconds_until_gone(entry_ms: int, window: Window, now_ms: int) -> int:
    """Whole seconds, rounded up, until an entry made at ``entry_ms`` leaves ``window``."""
    return -(-(entry_ms + window.ms - now_ms) // 1000)


def _remaining(count: WindowCount) -> int:
    return max(count.window.limit - count.count, 0)


def decide(counts: Sequence[WindowCount], now_ms: int, *, allowed: bool) -> Decision:
    """The headers and, on a refusal, ``Retry-After`` (S4-D3). Pure: no clock, no I/O.

    The binding window has the fewest requests left, the longer window on a
    tie. ``Reset`` is the time until its oldest counted request leaves it, so a
    first request in an empty window resets in one full window (C2).
    ``Retry-After`` is the longest wait among the full windows, at least 1.
    """
    binding = min(counts, key=lambda count: (_remaining(count), -count.window.seconds))
    reset = (
        binding.window.seconds
        if binding.oldest_ms is None
        else _seconds_until_gone(binding.oldest_ms, binding.window, now_ms)
    )
    headers = RateLimitHeaders(
        limit=binding.window.limit, remaining=_remaining(binding), reset_seconds=max(reset, 0)
    )
    if allowed:
        return Decision(allowed=True, headers=headers, retry_after=None)
    waits = [
        _seconds_until_gone(count.frees_ms, count.window, now_ms)
        for count in counts
        if count.frees_ms is not None
    ]
    return Decision(allowed=False, headers=headers, retry_after=max([1, *waits]))


def _parse(reply: Any, windows: tuple[Window, ...]) -> tuple[bool, list[WindowCount]]:
    """The script's flat integer reply, one (count, oldest, frees) triple per window."""
    allowed, *rest = (int(value) for value in reply)
    counts = [
        WindowCount(
            window=window,
            count=count,
            oldest_ms=oldest if count > 0 else None,
            frees_ms=frees if not allowed and count >= window.limit else None,
        )
        for window, (count, oldest, frees) in zip(windows, batched(rest, 3), strict=True)
    ]
    return allowed == 1, counts


def client_ip(request: Request) -> str:
    """The socket peer only (D2, S4-D5); forwarding headers are never read.

    An IPv4 address carried in IPv6 (``::ffff:a.b.c.d``) counts as the IPv4
    address, and a request without a known peer shares the ``unknown`` bucket.
    IPv6 ranges are not grouped. A peer that is not an IP address is used as
    the server reported it.
    """
    peer = request.client.host if request.client else ""
    if not peer:
        return UNKNOWN_PEER
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(address)


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


class RateLimiter:
    """The six §9.6 checks. Each returns if the request may go on and raises 429 if not.

    A check records its decision for the response headers (C6) before it
    returns or raises, so a later 4xx carries them too.
    """

    def __init__(
        self, settings: Settings, redis: RedisClient, clock: Callable[[], int] = _now_ms
    ) -> None:
        self._enabled = settings.rate_limit_enabled
        self._hasher = IdentifierHasher(settings)
        self._redis = redis
        self._clock = clock  # the application clock, in milliseconds (D18)

    async def check_login(self, request: Request, email: str) -> None:
        """Per IP + account (D1): after the body is validated, before the password check."""
        await self._check(LOGIN, f"{client_ip(request)}\x00{email.casefold()}")

    async def check_register(self, request: Request) -> None:
        """Per IP: after the body is validated."""
        await self._check(REGISTER, client_ip(request))

    async def check_refresh(self, claims: TokenClaims) -> None:
        """Per user: after the refresh token is verified, before the database."""
        if claims.type is not TokenType.REFRESH:
            raise ValueError("check_refresh takes verified refresh-token claims only")
        await self._check(REFRESH, str(claims.sub))

    async def check_content_read(self, user_id: uuid.UUID) -> None:
        """Per user: after bearer authentication, before the content query (ADR 0012)."""
        await self._check(CONTENT_READ, str(user_id))

    async def check_progress_write(self, user_id: uuid.UUID) -> None:
        """Per user: after authentication and validation, before any idempotency lookup,
        so a replayed key counts like any other request (ADR 0014)."""
        await self._check(PROGRESS_WRITE, str(user_id))

    async def check_quiz_attempt(self, user_id: uuid.UUID) -> None:
        """Per user: after authentication and validation, before any idempotency lookup."""
        await self._check(QUIZ_ATTEMPT, str(user_id))

    async def check_role_play_decision(self, user_id: uuid.UUID) -> None:
        """Per user, 60 per hour (§9.6): before any idempotency lookup, so replays count."""
        await self._check(ROLE_PLAY_DECISION, str(user_id))

    async def check_ai_teacher(self, user_id: uuid.UUID) -> None:
        """Per user, 20 per hour and 200 per day (§9.6), before any model call."""
        await self._check(AI_TEACHER, str(user_id))

    async def check_ai_document(self, user_id: uuid.UUID) -> None:
        """Per user, 5 uploads per day (§9.6 v3.5), before the body is read into Redis."""
        await self._check(AI_DOCUMENT, str(user_id))

    async def check_scenario(self, user_id: uuid.UUID) -> None:
        """Per user, 15 per hour (§9.6 "Scenario Engine"), before any model call."""
        await self._check(SCENARIO, str(user_id))

    async def _check(self, group: RateLimitGroup, subject: str) -> None:
        if not self._enabled:
            return
        digest = self._hasher.digest(group.purpose, subject)
        keys = [f"cx:rl:{{{group.name}:{digest}}}:{window.seconds}" for window in group.windows]
        now_ms = self._clock()
        args: list[int | str] = [now_ms, f"{now_ms}:{secrets.token_hex(8)}"]
        for window in group.windows:
            args += [window.limit, window.ms]

        async def evaluate(client: Redis) -> Any:
            # register_script sends the script by hash and loads it on NOSCRIPT.
            return await client.register_script(_SCRIPT)(keys=keys, args=args)

        allowed, counts = _parse(await self._redis.run(evaluate), group.windows)
        decision = decide(counts, now_ms, allowed=allowed)
        record_rate_limit(decision.headers)
        if not decision.allowed:
            logging.getLogger(f"app.rate_limit.{group.name}").warning("rate_limit_exceeded")
            raise AppError(
                ErrorCode.RATE_LIMITED, headers={"Retry-After": str(decision.retry_after)}
            )
