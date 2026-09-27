"""Alembic environment — §8.2, REQ-DB-004, REQ-CI-004.

Migrations run over the async asyncpg driver (P3-D1) against the database
named by:

1. ``config.attributes["database_url"]``, when a caller passes one — the test
   suite uses this to point migrations at ``TEST_DATABASE_URL``; otherwise
2. the application's ``DATABASE_URL``, loaded through the database-only
   settings (ADR 0011, D9): migrations never need the application's other
   secrets, and a missing value fails fast by name without echoing a value
   (REQ-ENV-004).

The URL is never read from ``alembic.ini`` and never printed. The model
metadata is the target, so ``alembic check`` fails on any drift between the
models and the migration history.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import load_database_settings_or_exit
from app.core.logging import configure_logging
from app.db.models import Base

config = context.config


def _database_url() -> str:
    passed = config.attributes.get("database_url")
    if passed:
        return str(passed)
    return load_database_settings_or_exit().database_url


def _migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _run() -> None:
    engine = create_async_engine(_database_url(), poolclass=pool.NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (--sql) migrations are not supported; run them against a database.")
if config.cmd_opts is not None:  # invoked from the alembic CLI: JSON logs, like the app
    configure_logging("INFO")
asyncio.run(_run())
