"""One database session for a Part III command (REQ-ENV-004, ADR 0011 D9).

The URL comes from ``DATABASE_URL`` through the database-only settings, which
fail fast by name and never echo a value; tests pass their own URL. A
read-only session runs ``SET TRANSACTION READ ONLY`` first, so a dry run
cannot write even by mistake. Leaving the block normally commits; an exception
rolls everything back.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import load_database_settings_or_exit


def database_url(override: str | None) -> str:
    return override if override is not None else load_database_settings_or_exit().database_url


@asynccontextmanager
async def session_scope(url: str, *, read_only: bool) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
            if read_only:
                await session.execute(text("SET TRANSACTION READ ONLY"))
            yield session
    finally:
        await engine.dispose()
