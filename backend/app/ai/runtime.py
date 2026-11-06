"""The AI providers one application instance uses — ADR 0016.

Built on first use, never at startup: constructing the clients opens no connection, and an
application with every AI switch off never builds them. Tests replace ``app.state.ai_runtime``
with fakes; nothing else in ``app/`` names a provider.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.client import AiProvider, GeminiClient
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore, VectorStore
from app.core.config import Settings
from app.core.redis import RedisClient


@dataclass(frozen=True)
class AiRuntime:
    provider: AiProvider
    store: VectorStore


def build_runtime(settings: Settings, redis: RedisClient) -> AiRuntime:
    """The real providers, metered against the shared daily ceilings (REQ-COST-003).

    Raises ``AiUnavailable`` when a key or the index is missing."""
    return AiRuntime(GeminiClient(settings, DailyQuota(redis, settings)), ChromaStore(settings))
