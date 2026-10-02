"""Database engine, sessions and the readiness probe — §8.2, REQ-PERF-004, REQ-OBS-005.

One :class:`Database` per application instance owns the async engine and its
session factory. Nothing connects at construction: the first connection is
opened by the first query or readiness probe, so building the app never needs a
reachable database.

The engine never echoes SQL and hides bound parameters from its own error
messages, so neither a query value nor the DSN can reach a log line
(REQ-OBS-003). The pool is sized explicitly from configuration (REQ-PERF-004).

A connection attempt gives up after ``CONNECT_TIMEOUT_SECONDS`` (the driver's
own default is 60 s), and a failure to connect surfaces as
:class:`DatabaseUnavailableError` (ADR 0011, D12), so the request boundary can
answer 503 for exactly the failures that mean the database is out of reach.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event, select
from sqlalchemy.engine.interfaces import DBAPIConnection, Dialect
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import ConnectionPoolEntry

from app.core.config import Settings

#: Name of the readiness check. Neutral on purpose: readiness must not reveal
#: which provider backs the service (REQ-OBS-005, Phase 2 decision D2).
READINESS_CHECK_NAME = "database"

#: How long one connection attempt may take (ADR 0011, D12).
CONNECT_TIMEOUT_SECONDS = 2.0


class DatabaseUnavailableError(Exception):
    """A connection to the database could not be established (ADR 0011, D12).

    Carries no message: the driver's own error, which can name the host, the
    role or the database, stays on ``__cause__`` and is never rendered.
    """


def _is_connect_failure(exc: BaseException) -> bool:
    """Whether a failure while connecting means the database is out of reach.

    Refused, unreachable or silent past the timeout (``OSError``, which
    ``TimeoutError`` is), or the server answering the attempt with a
    PostgreSQL error — rejected login, unknown database, too many
    connections — which carries a SQLSTATE. A programming error has neither.
    """
    return isinstance(exc, OSError) or isinstance(getattr(exc, "sqlstate", None), str)


def _connect_failing_closed(
    dialect: Dialect,
    _record: ConnectionPoolEntry,
    cargs: tuple[Any, ...],
    cparams: dict[str, Any],
) -> DBAPIConnection:
    """The engine's ``do_connect`` hook: connect exactly as the dialect would,
    and turn a failure to reach the database into DatabaseUnavailableError."""
    try:
        return dialect.connect(*cargs, **cparams)
    except Exception as exc:
        if _is_connect_failure(exc):
            raise DatabaseUnavailableError from exc
        raise


def is_connection_failure(exc: BaseException) -> bool:
    """Whether a failure during request-path database work means "unavailable".

    True for a connection that could not be established, or for a DBAPI error
    SQLAlchemy recognised as a lost connection. SQL errors and every other
    failure are not: they stay 500.
    """
    if isinstance(exc, DatabaseUnavailableError):
        return True
    return isinstance(exc, DBAPIError) and exc.connection_invalidated


class Database:
    """The engine and session factory of one application instance."""

    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            echo=False,
            hide_parameters=True,
            connect_args={"timeout": CONNECT_TIMEOUT_SECONDS},
        )
        event.listen(self.engine.sync_engine, "do_connect", _connect_failing_closed)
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
