"""Dependency provider tests — §7.2 ``core/deps``."""

from __future__ import annotations

import pytest

from app.core import readiness
from app.core.config import Environment, LogLevel, Settings, get_settings
from app.core.deps import get_app_settings, get_readiness_registry


def test_readiness_provider_returns_the_process_registry() -> None:
    assert get_readiness_registry() is readiness.registry


def test_readiness_provider_resolves_lazily(monkeypatch: pytest.MonkeyPatch) -> None:
    """The provider must read the current registry, not one bound at import."""
    replacement = readiness.ReadinessRegistry()
    monkeypatch.setattr(readiness, "registry", replacement)

    assert get_readiness_registry() is replacement


def test_settings_provider_returns_the_cached_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = Settings(
        app_env=Environment.STAGING,
        log_level=LogLevel.WARNING,
        api_base_path="/api/v1",
    )
    monkeypatch.setattr("app.core.config.Settings", lambda **_: expected)
    get_settings.cache_clear()
    try:
        assert get_app_settings() is expected
    finally:
        get_settings.cache_clear()
