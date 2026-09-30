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
- ``is_revoked`` is ``EXISTS``.
- Cleanup is the key's own expiry; there is no background job.
- Every operation goes through ``RedisClient.run``: any Redis failure is 503
  ``UPSTREAM_UNAVAILABLE``, never "not revoked" (B12). No retry, no local copy.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from redis.asyncio import Redis

from app.core.redis import RedisClient
from app.core.tokens import TokenClaims, TokenType


def _key(claims: TokenClaims) -> str:
    if claims.type is not TokenType.ACCESS:
        raise ValueError("the denylist takes verified access-token claims only")
    return f"cx:deny:{claims.jti}"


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

    async def is_revoked(self, claims: TokenClaims) -> bool:
        """True if the token was revoked. A Redis failure raises 503, never False."""
        key = _key(claims)

        async def exists(client: Redis) -> int:
            return int(await client.exists(key))

        return await self._redis.run(exists) == 1
