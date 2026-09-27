"""Dependency provider tests — §7.2 ``core/deps``."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from starlette.requests import Request

from app.core.config import Environment, LogLevel, Settings, get_settings
from app.core.deps import get_app_settings, get_readiness_registry, get_redis
from app.core.readiness import ReadinessRegistry
from app.core.redis import RedisClient
from app.db.session import Database
from app.main import create_app
from tests.conftest import AUTH_TEST_SETTINGS, NO_ENV_FILE, PLACEHOLDER_REDIS_URL


def _request_for(app: FastAPI) -> Request:
    return Request({"type": "http", "app": app, "headers": []})


def test_readiness_provider_returns_this_apps_registry(settings: Settings) -> None:
    """Each application owns its registry; two apps never share one."""
    first, second = create_app(settings), create_app(settings)

    assert isinstance(get_readiness_registry(_request_for(first)), ReadinessRegistry)
    assert get_readiness_registry(_request_for(first)) is first.state.readiness_registry
    assert get_readiness_registry(_request_for(first)) is not get_readiness_registry(
        _request_for(second)
    )


def test_each_app_gets_its_own_database(settings: Settings) -> None:
    first, second = create_app(settings), create_app(settings)

    assert isinstance(first.state.database, Database)
    assert first.state.database is not second.state.database


def test_each_app_gets_its_own_redis_client(settings: Settings) -> None:
    first, second = create_app(settings), create_app(settings)

    assert isinstance(get_redis(_request_for(first)), RedisClient)
    assert get_redis(_request_for(first)) is first.state.redis
    assert get_redis(_request_for(first)) is not get_redis(_request_for(second))


def test_settings_provider_returns_the_cached_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = Settings(
        app_env=Environment.STAGING,
        log_level=LogLevel.WARNING,
        api_base_path="/api/v1",
        database_url="postgresql+asyncpg://placeholder@127.0.0.1:9/unused",
        db_pool_size=1,
        db_max_overflow=0,
        redis_url=SecretStr(PLACEHOLDER_REDIS_URL),
        **AUTH_TEST_SETTINGS,
        **NO_ENV_FILE,
    )
    monkeypatch.setattr("app.core.config.Settings", lambda **_: expected)
    get_settings.cache_clear()
    try:
        assert get_app_settings() is expected
    finally:
        get_settings.cache_clear()
