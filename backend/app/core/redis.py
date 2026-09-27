"""Redis — §8.2; ADR 0011 (K5, B12).

One client per application, built from ``REDIS_URL`` and connected lazily:
building the app opens no connection. Every Redis operation goes through
:meth:`RedisClient.run`, which is where the fail-closed rule lives (B12): any
Redis failure — refused, timed out, rejected credentials or an error reply —
becomes ``UPSTREAM_UNAVAILABLE`` (HTTP 503). There is no in-process fallback
and no retry. The raw driver stays private to this module.

The timeouts are explicit because redis-py 8 otherwise waits 5 s per socket
operation and retries, and a request must fail fast instead.

The URL carries a password. It is taken from the settings once and handed to
the driver; it is never logged, and the driver's own ``repr`` omits it.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

READINESS_CHECK_NAME = "cache"
CONNECT_TIMEOUT_SECONDS = 1.0
SOCKET_TIMEOUT_SECONDS = 1.0

_log = logging.getLogger("app.redis")


class RedisClient:
    """This application's Redis connection pool, behind one guarded entry point."""

    def __init__(self, settings: Settings) -> None:
        self._client = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=CONNECT_TIMEOUT_SECONDS,
            socket_timeout=SOCKET_TIMEOUT_SECONDS,
            retry=Retry(NoBackoff(), 0),
        )

    async def run[T](self, operation: Callable[[Redis], Awaitable[T]]) -> T:
        """Run ``operation`` against Redis, failing closed (B12).

        Any Redis, socket or timeout failure is logged by type and becomes
        ``AppError(UPSTREAM_UNAVAILABLE)``; the caller never sees a partial
        answer or a substitute value.
        """
        try:
            return await operation(self._client)
        except (RedisError, OSError, TimeoutError) as exc:
            # The formatter records the type and stack frames, never the
            # message, which can name hosts (REQ-OBS-003).
            _log.error(
                "redis_unavailable",
                exc_info=exc,
                extra={"error_code": ErrorCode.UPSTREAM_UNAVAILABLE.value},
            )
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE) from exc

    async def ping(self) -> None:
        """Readiness (REQ-OBS-005). Raises on any failure; the registry reports ``down``."""
        await self._client.ping()

    async def close(self) -> None:
        """Release the connection pool; called when the application stops."""
        await self._client.aclose()
