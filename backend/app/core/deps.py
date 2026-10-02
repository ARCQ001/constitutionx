"""Shared FastAPI dependencies — §7.2 ``core/deps``.

Routes resolve collaborators through these providers rather than importing
module-level singletons, so a dependency can be substituted at the edge without
mutating global state. Each application instance carries its own readiness
registry, database and Redis client on ``app.state`` (set in
:func:`app.main.create_app`).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import readiness
from app.core.config import Settings, get_settings
from app.core.denylist import AccessTokenDenylist
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.core.redis import RedisClient
from app.core.tokens import TokenService
from app.db.session import Database, DatabaseUnavailableError, is_connection_failure

_log = logging.getLogger("app.database")


def get_readiness_registry(request: Request) -> readiness.ReadinessRegistry:
    """This application's readiness registry — REQ-OBS-005."""
    registry: readiness.ReadinessRegistry = request.app.state.readiness_registry
    return registry


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session for one request, closed when the request ends — §8.2.

    If the request's database work cannot reach the database — it refuses,
    stays silent past the connect timeout, rejects the login, or drops the
    connection mid-request — the request answers 503 UPSTREAM_UNAVAILABLE
    (ADR 0011, D12). Only those failures: SQL errors and anything else the
    route raises propagate unchanged and stay 500.
    """
    database: Database = request.app.state.database
    async with database.sessions() as session:
        try:
            yield session
        except (DatabaseUnavailableError, DBAPIError) as exc:
            if not is_connection_failure(exc):
                raise
            # The driver's error is logged by type and stack only; its
            # message can name the host, role or database (REQ-OBS-003).
            _log.error(
                "database_unavailable",
                exc_info=exc.__cause__ or exc,
                extra={"error_code": ErrorCode.UPSTREAM_UNAVAILABLE.value},
            )
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE) from exc


def get_redis(request: Request) -> RedisClient:
    """This application's Redis client — ADR 0011. Operations go through ``run()``."""
    client: RedisClient = request.app.state.redis
    return client


def get_password_hasher(request: Request) -> PasswordHasher:
    """This application's Argon2id hasher; one per app, so one hashing semaphore."""
    hasher: PasswordHasher = request.app.state.password_hasher
    return hasher


def get_rate_limiter(request: Request) -> RateLimiter:
    """This application's Redis rate limiter — §9.6, ADR 0011."""
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


def get_token_service(request: Request) -> TokenService:
    """This application's JWT issuer and verifier — ADR 0011."""
    tokens: TokenService = request.app.state.token_service
    return tokens


def get_identifier_hasher(request: Request) -> IdentifierHasher:
    """This application's keyed identifier hashing — REQ-OBS-003 (spec v3.2)."""
    identifiers: IdentifierHasher = request.app.state.identifier_hasher
    return identifiers


def get_denylist(request: Request) -> AccessTokenDenylist:
    """This application's access-token denylist — REQ-SEC-006, ADR 0011."""
    denylist: AccessTokenDenylist = request.app.state.denylist
    return denylist


def get_app_settings() -> Settings:
    """The cached configuration — §39."""
    return get_settings()
