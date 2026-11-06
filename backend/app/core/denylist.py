"""Access-token denylist — REQ-SEC-006; ADR 0011 (B12, Redis); Stage 4 decisions
S4-D1 and S4-D2.

Logout revokes the access token it was called with: the token's ``jti`` is kept
in Redis as ``cx:deny:<jti>`` until the token itself would expire, and every
authenticated request checks it (Stage 7).

- Only verified access-token claims are accepted; refresh claims raise (S4-D2).
- ``revoke`` computes ``ttl_ms = exp * 1000 - now_ms`` from the application
  clock. A token that has already expired writes nothing; otherwise
  ``SET key 1 PX ttl_ms``, so the entry never outlives the token (S4-D1).
  Revoking twice just sets the same expiry again.
- ``revoke_before_session`` ends every earlier access token of one account at
  the start of a new session (a restored account, §47.1). Access tokens carry
  no session id and whole-second ``iat``, so an old token can share the new
  one's second, and with clocks differing between instances an old token can
  even be stamped later than the new one. The boundary is therefore a second
  — the later of the new token's ``iat`` and ``through``, the latest any
  earlier token of the account can carry — plus the new session's own token:
  ``cx:deny-before:<user id> = "<second>:<jti>"``. A token of that account is
  revoked if its ``iat`` is at or before that second and its ``jti`` is any
  other. Only the one token the server issued with the boundary survives; no
  old token can carry its fresh, random ``jti``.
- The boundary is written by one Lua script, atomically: it never replaces a
  later boundary with an earlier one (a refused write leaves the key and its
  expiry untouched), and it never shortens the key's expiry. At an equal
  second the later write's token is the one kept: restorations of one account
  run one after another under its row lock, and an earlier one's token was
  then ended by the deletion that preceded the later.
- Expiry. A covered token has ``iat <= S`` (the boundary second) and
  ``exp = iat + L`` (the configured access lifetime, the same on every
  instance), and is verified with no leeway, so it is valid only before
  ``S + L``. The key is written once the new token exists, at a time ``W`` with
  ``W >= first.iat``, and kept for ``S - first.iat + L + 1 + CLOCK_SKEW_SECONDS``
  seconds: until at least ``S + L + 1 + CLOCK_SKEW_SECONDS`` on the clock that
  stamped ``first``. That holds for a future ``S`` too (a token stamped by an
  instance whose clock is ahead), since ``S`` is part of the reach. It assumes
  that every instance's clock, and Redis's, is within ``CLOCK_SKEW_SECONDS`` of
  that one; beyond that, or if Redis loses the key, protection is not claimed.
- ``is_revoked`` reads both keys in one round trip (``MGET``).
- Cleanup is the key's own expiry; there is no background job.
- Every operation goes through ``RedisClient.run``: any Redis failure is 503
  ``UPSTREAM_UNAVAILABLE``, never "not revoked" (B12). No retry, no local copy.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from redis.asyncio import Redis

from app.core.redis import RedisClient
from app.core.tokens import TokenClaims, TokenType


def _key(claims: TokenClaims) -> str:
    if claims.type is not TokenType.ACCESS:
        raise ValueError("the denylist takes verified access-token claims only")
    return f"cx:deny:{claims.jti}"


def _boundary_key(user_id: uuid.UUID) -> str:
    return f"cx:deny-before:{user_id}"


#: How far apart instance and Redis clocks are assumed to be, at most, for a
#: boundary's expiry. A longer keep only refuses the same tokens for longer.
CLOCK_SKEW_SECONDS = 60

#: Writes ``ARGV[1]:ARGV[2]`` unless a later boundary is set, kept for the longer
#: of ``ARGV[3]`` ms and what the key already has left: never shortened.
_SET_BOUNDARY = """
local current = redis.call('GET', KEYS[1])
local keep = tonumber(ARGV[3])
if current then
  local second = tonumber(string.match(current, '^(%d+):'))
  if second and second > tonumber(ARGV[1]) then
    return 0
  end
  local left = redis.call('PTTL', KEYS[1])
  if left > keep then
    keep = left
  end
end
redis.call('SET', KEYS[1], ARGV[1] .. ':' .. ARGV[2], 'PX', keep)
return 1
"""


def _boundary(stored: object) -> tuple[int, str]:
    """A stored boundary, as Redis returns it (bytes or text): ``(second, jti)``."""
    text = stored.decode() if isinstance(stored, bytes) else str(stored)
    second, _, jti = text.partition(":")
    return int(second), jti


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


class AccessTokenDenylist:
    """Revoked access tokens, each kept only for the rest of its lifetime."""

    def __init__(self, redis: RedisClient, clock: Callable[[], int] = _now_ms) -> None:
        self._redis = redis
        self._clock = clock  # the application clock, in milliseconds (D18)

    async def revoke(self, claims: TokenClaims) -> None:
        """Deny the token until it expires; nothing is written if it already has."""
        key = _key(claims)
        ttl_ms = claims.exp * 1000 - self._clock()
        if ttl_ms <= 0:
            return

        async def deny(client: Redis) -> None:
            await client.set(key, 1, px=ttl_ms)

        await self._redis.run(deny)

    async def revoke_before_session(
        self, user_id: uuid.UUID, first: TokenClaims, through: int
    ) -> None:
        """End every access token of ``user_id`` issued at or before the boundary
        second — the later of ``first.iat`` and ``through`` (whole seconds) —
        except ``first``, the new session's own token. Kept until one second plus
        ``CLOCK_SKEW_SECONDS`` after the latest any covered token can expire.
        Never moves an existing boundary backwards, nor shortens its expiry."""
        if first.type is not TokenType.ACCESS or first.sub != user_id:
            raise ValueError("a session boundary takes the new session's access token")
        key = _boundary_key(user_id)
        second = max(first.iat, through)
        lifetime = first.exp - first.iat
        # Covered tokens are valid only before second + lifetime (no leeway).
        keep_ms = (second - first.iat + lifetime + 1 + CLOCK_SKEW_SECONDS) * 1000

        async def write(client: Redis) -> None:
            await client.eval(_SET_BOUNDARY, 1, key, second, str(first.jti), keep_ms)

        await self._redis.run(write)

    async def is_revoked(self, claims: TokenClaims) -> bool:
        """True if the token was revoked, alone or by its account's session
        boundary. A Redis failure raises 503, never False."""
        keys = [_key(claims), _boundary_key(claims.sub)]

        async def read(client: Redis) -> list[object]:
            return list(await client.mget(keys))

        denied, boundary = await self._redis.run(read)
        if denied is not None:
            return True
        if boundary is None:
            return False
        second, kept = _boundary(boundary)
        return claims.iat <= second and str(claims.jti) != kept
