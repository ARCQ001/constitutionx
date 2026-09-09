"""Readiness check registry — REQ-OBS-005.

``/health/ready`` reports whether every backing dependency this process needs is
reachable. Phase 0 wires no dependencies, so the registry starts empty and the
service is ready as soon as it is running. Each later phase registers its own
check (Phase 3 PostgreSQL, Phase 2/4 Redis, Phase 8 object storage, Phase 11
Pinecone, Phase 12 Gemini) rather than editing this module.

Provider error detail MUST NOT reach the response (REQ-OBS-005): a failing
check reports ``down`` and nothing else. The cause belongs in the logs.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum

CheckFn = Callable[[], Awaitable[None]]

DEFAULT_CHECK_TIMEOUT_SECONDS = 2.0


class CheckStatus(StrEnum):
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: CheckStatus


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    ready: bool
    checks: tuple[CheckResult, ...]


class ReadinessRegistry:
    """Holds the named dependency checks for this process."""

    def __init__(self, timeout_seconds: float = DEFAULT_CHECK_TIMEOUT_SECONDS) -> None:
        self._checks: dict[str, CheckFn] = {}
        self._timeout_seconds = timeout_seconds

    def register(self, name: str, check: CheckFn) -> None:
        if name in self._checks:
            raise ValueError(f"readiness check already registered: {name}")
        self._checks[name] = check

    async def _run_one(self, name: str, check: CheckFn) -> CheckResult:
        """Run a single check. Any failure or timeout is reported as ``down``."""
        try:
            await asyncio.wait_for(check(), timeout=self._timeout_seconds)
        except Exception:  # noqa: BLE001 — cause is logged, never returned (REQ-OBS-005)
            return CheckResult(name=name, status=CheckStatus.DOWN)
        return CheckResult(name=name, status=CheckStatus.UP)

    async def evaluate(self) -> ReadinessReport:
        """Run every registered check concurrently and summarise the outcome."""
        results = await asyncio.gather(
            *(self._run_one(name, check) for name, check in self._checks.items())
        )
        ordered = tuple(sorted(results, key=lambda result: result.name))
        return ReadinessReport(
            ready=all(result.status is CheckStatus.UP for result in ordered),
            checks=ordered,
        )


registry = ReadinessRegistry()
