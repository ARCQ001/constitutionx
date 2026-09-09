"""Shared FastAPI dependencies — §7.2 ``core/deps``.

Routes resolve collaborators through these providers rather than importing
module-level singletons, so a dependency can be substituted at the edge without
mutating global state.
"""

from __future__ import annotations

from app.core import readiness
from app.core.config import Settings, get_settings


def get_readiness_registry() -> readiness.ReadinessRegistry:
    """The process-wide readiness registry — REQ-OBS-005."""
    return readiness.registry


def get_app_settings() -> Settings:
    """The cached configuration — §39."""
    return get_settings()
