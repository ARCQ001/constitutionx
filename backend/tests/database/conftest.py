"""Fixtures for tests that need a real PostgreSQL database.

The database comes from ``TEST_DATABASE_URL`` — read from the environment or a
git-ignored ``backend/.env`` — and never from the application's
``DATABASE_URL`` (ADR 0010, decision A6). If it is missing, every test here
**fails**; none is skipped (REQ-CI-002).

The URL carries a password. It is never printed, never asserted on and never
used as a test id. The fixtures hand it out as a SecretStr, because a failing
test's report shows its arguments and the values in a failed assertion; it is
unwrapped only where a library needs the raw string.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import column, inspect, select, table
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Environment, LogLevel, Settings
from tests.conftest import AUTH_TEST_SETTINGS, NO_ENV_FILE, PLACEHOLDER_REDIS_URL
from tests.database.target_guard import target_problems
from tests.schema_spec import TABLES

_ASYNCPG_SCHEME = "postgresql+asyncpg://"
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


class _TestDatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    test_database_url: SecretStr | None = None
    #: Read only to prove the test target is not the application's database.
    database_url: SecretStr | None = None


@pytest.fixture(scope="session")
def test_database_url() -> SecretStr:
    settings = _TestDatabaseSettings()
    url = settings.test_database_url
    if url is None or not url.get_secret_value():
        pytest.fail(
            "TEST_DATABASE_URL is not set. Database tests fail rather than skip "
            "(REQ-CI-002). See docs/adr/0010 for the local test-database setup.",
            pytrace=False,
        )
    if not url.get_secret_value().startswith(_ASYNCPG_SCHEME):
        pytest.fail(f"TEST_DATABASE_URL must be a {_ASYNCPG_SCHEME} URL.", pytrace=False)
    # Before anything migrates or deletes: the target must be the disposable test database.
    app = settings.database_url
    problems = target_problems(
        url.get_secret_value(), None if app is None else app.get_secret_value()
    )
    if problems:
        pytest.fail(
            f"Refusing to touch the database: {'; '.join(problems)}. See docs/adr/0010.",
            pytrace=False,
        )
    return url


def alembic_config(url: SecretStr) -> Config:
    """The project's Alembic configuration, pointed at ``url`` (never printed)."""
    config = Config(str(_ALEMBIC_INI))
    config.attributes["database_url"] = url.get_secret_value()  # env.py needs the raw URL
    return config


def _foreign_objects(url: SecretStr) -> tuple[int, str | None]:
    """Tables outside this schema, and the recorded Alembic revision, if any."""

    def read(connection: Connection) -> tuple[int, str | None]:
        names = set(inspect(connection).get_table_names())
        foreign = names - set(TABLES) - {"alembic_version"}
        revision = None
        if "alembic_version" in names:
            versions = table("alembic_version", column("version_num"))
            revision = connection.execute(select(versions.c.version_num)).scalar()
        return len(foreign), revision

    async def run() -> tuple[int, str | None]:
        engine = create_async_engine(url.get_secret_value(), poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(read)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _refuse_foreign_database(url: SecretStr) -> None:
    """Never migrate a database this schema does not own.

    The suite downgrades to ``base`` and upgrades again. Pointed at a database
    holding other tables — a legacy ConstitutionX database, say — that could
    collide with or drop data it does not own. Legacy data is never touched
    (REQ-GRN-003, REQ-GRN-006), so the run stops instead. Only a count is
    reported: the foreign schema is not read for its structure.
    """
    foreign, revision = _foreign_objects(url)
    known = {
        script.revision
        for script in ScriptDirectory.from_config(alembic_config(url)).walk_revisions()
    }
    unknown_revision = revision is not None and revision not in known
    if foreign or unknown_revision:
        pytest.fail(
            "TEST_DATABASE_URL points at a database this schema does not own "
            f"({foreign} foreign table(s), unknown migration revision: {unknown_revision}). "
            "Refusing to migrate it. Use an empty database (ADR 0010).",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def migrated_url(test_database_url: SecretStr) -> SecretStr:
    """The test database, rebuilt from nothing through the migration chain once per run.

    Starting from ``downgrade base`` means every run begins from a fresh schema,
    exactly as CI stage 11 does on its throwaway database. A database holding
    anything this schema does not own is refused first.
    """
    _refuse_foreign_database(test_database_url)
    config = alembic_config(test_database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return test_database_url


@pytest.fixture
async def db(migrated_url: SecretStr) -> AsyncIterator[AsyncConnection]:
    """A connection inside a transaction that is always rolled back."""
    engine = create_async_engine(
        migrated_url.get_secret_value(), poolclass=NullPool, hide_parameters=True
    )
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                yield connection
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
async def session(db: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """An ORM session on ``db``; its commits become savepoints of the outer transaction."""
    async with AsyncSession(bind=db, join_transaction_mode="create_savepoint") as orm_session:
        yield orm_session


def settings_for(
    url: str | SecretStr, redis_url: str | SecretStr = PLACEHOLDER_REDIS_URL
) -> Settings:
    """Application settings pointed at ``url`` (a test or deliberately broken DSN).

    ``redis_url`` defaults to a placeholder that is never connected; readiness
    tests pass the suite's own Redis database.
    """
    return Settings(
        app_env=Environment.DEVELOPMENT,
        log_level=LogLevel.INFO,
        api_base_path="/api/v1",
        # Settings.database_url is a plain str: unwrapped here, and only here.
        database_url=url.get_secret_value() if isinstance(url, SecretStr) else url,
        db_pool_size=2,
        db_max_overflow=0,
        redis_url=redis_url if isinstance(redis_url, SecretStr) else SecretStr(redis_url),
        **AUTH_TEST_SETTINGS,
        **NO_ENV_FILE,
    )
