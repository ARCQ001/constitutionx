"""Fixtures for tests that need a real PostgreSQL database.

The database comes from ``TEST_DATABASE_URL`` — read from the environment or a
git-ignored ``backend/.env`` — and never from the application's
``DATABASE_URL`` (ADR 0010, decision A6). If it is missing, every test here
**fails**; none is skipped (REQ-CI-002).

The URL carries a password. It is never printed, never asserted on (a failed
assertion would render it) and never used as a test id.
"""

from __future__ import annotations

import pytest
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import Environment, LogLevel, Settings

_ASYNCPG_SCHEME = "postgresql+asyncpg://"


class _TestDatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    test_database_url: str | None = None


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = _TestDatabaseSettings().test_database_url
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL is not set. Database tests fail rather than skip "
            "(REQ-CI-002). See docs/adr/0010 for the local test-database setup.",
            pytrace=False,
        )
    if not url.startswith(_ASYNCPG_SCHEME):
        pytest.fail(f"TEST_DATABASE_URL must be a {_ASYNCPG_SCHEME} URL.", pytrace=False)
    return url


def settings_for(url: str) -> Settings:
    """Application settings pointed at ``url`` (a test or deliberately broken DSN)."""
    return Settings(
        app_env=Environment.DEVELOPMENT,
        log_level=LogLevel.INFO,
        api_base_path="/api/v1",
        database_url=url,
        db_pool_size=2,
        db_max_overflow=0,
    )
