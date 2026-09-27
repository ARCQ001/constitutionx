"""Shared test fixtures.

Tests build ``Settings`` explicitly rather than reading a ``.env``, so a
developer machine's environment can never change a test outcome.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, LogLevel, Settings
from app.core.deps import get_readiness_registry
from app.core.readiness import ReadinessRegistry
from app.main import create_app

TEST_BASE_PATH = "/api/v1"

# A well-formed DSN that is never connected to: building the app opens no
# connection, and tests that need a real database use TEST_DATABASE_URL
# (tests/database/). Port 9 is the discard port.
PLACEHOLDER_DSN = "postgresql+asyncpg://placeholder@127.0.0.1:9/unused"

# Settings otherwise reads backend/.env, which holds a developer's real secrets:
# a value there could change a test outcome or be rendered into a failure
# message. ``_env_file`` is a pydantic-settings argument that mypy's view of the
# ``Settings`` signature omits; passing it through this mapping keeps strict
# typing without a suppression.
NO_ENV_FILE: dict[str, Any] = {"_env_file": None}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env=Environment.DEVELOPMENT,
        log_level=LogLevel.INFO,
        api_base_path=TEST_BASE_PATH,
        database_url=PLACEHOLDER_DSN,
        db_pool_size=1,
        db_max_overflow=0,
        **NO_ENV_FILE,
    )


@pytest.fixture
def readiness_registry() -> ReadinessRegistry:
    """An empty registry, isolated per test. Never the process-wide one."""
    return ReadinessRegistry()


@pytest.fixture
async def client(
    settings: Settings, readiness_registry: ReadinessRegistry
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.dependency_overrides[get_readiness_registry] = lambda: readiness_registry
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
