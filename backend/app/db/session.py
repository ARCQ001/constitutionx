"""Database engine, sessions and the readiness probe — §8.2, REQ-PERF-004, REQ-OBS-005.

One :class:`Database` per application instance owns the async engine and its
session factory. Nothing connects at construction: the first connection is
opened by the first query or readiness probe, so building the app never needs a
reachable database.

The engine never echoes SQL and hides bound parameters from its own error
messages, so neither a query value nor the DSN can reach a log line
(REQ-OBS-003). The pool is sized explicitly from configuration (REQ-PERF-004).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

#: Name of the readiness check. Neutral on purpose: readiness must not reveal
#: which provider backs the service (REQ-OBS-005, Phase 2 decision D2).
READINESS_CHECK_NAME = "database"


class Database:
    """The engine and session factory of one application instance."""

    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            echo=False,
            hide_parameters=True,
        )
        self.sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine, expire_on_commit=False
        )

    async def ping(self) -> None:
        """One round trip to the database. Raises if it cannot be completed."""
        async with self.engine.connect() as connection:
            await connection.execute(select(1))

    async def dispose(self) -> None:
        """Close every pooled connection. Called when the application stops."""
        await self.engine.dispose()
