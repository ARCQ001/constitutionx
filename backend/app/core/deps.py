"""Shared FastAPI dependencies — §7.2 ``core/deps``.

Routes resolve collaborators through these providers rather than importing
module-level singletons, so a dependency can be substituted at the edge without
mutating global state. Each application instance carries its own readiness
registry, database and Redis client on ``app.state`` (set in
:func:`app.main.create_app`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import readiness
from app.core.config import Settings, get_settings
from app.core.redis import RedisClient
from app.db.session import Database


def get_readiness_registry(request: Request) -> readiness.ReadinessRegistry:
    """This application's readiness registry — REQ-OBS-005."""
    registry: readiness.ReadinessRegistry = request.app.state.readiness_registry
    return registry


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session for one request, closed when the request ends — §8.2."""
    database: Database = request.app.state.database
    async with database.sessions() as session:
        yield session


def get_redis(request: Request) -> RedisClient:
    """This application's Redis client — ADR 0011. Operations go through ``run()``."""
    client: RedisClient = request.app.state.redis
    return client


def get_app_settings() -> Settings:
    """The cached configuration — §39."""
    return get_settings()
