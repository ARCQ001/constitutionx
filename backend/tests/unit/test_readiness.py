"""Readiness registry tests — REQ-OBS-005."""

from __future__ import annotations

import asyncio

import pytest

from app.core.readiness import CheckStatus, ReadinessRegistry


async def test_empty_registry_is_ready() -> None:
    """Phase 0 wires no dependency, so the process is ready once it runs."""
    report = await ReadinessRegistry().evaluate()
    assert report.ready is True
    assert report.checks == ()


async def test_passing_check_reports_up() -> None:
    registry = ReadinessRegistry()

    async def ok() -> None:
        return None

    registry.register("postgres", ok)
    report = await registry.evaluate()

    assert report.ready is True
    assert [(c.name, c.status) for c in report.checks] == [("postgres", CheckStatus.UP)]


async def test_failing_check_reports_down_without_provider_detail() -> None:
    """A provider error must not escape into the report (REQ-OBS-005)."""
    registry = ReadinessRegistry()

    async def broken() -> None:
        raise RuntimeError("connection refused to db.internal:5432")

    registry.register("postgres", broken)
    report = await registry.evaluate()

    assert report.ready is False
    assert report.checks[0].status is CheckStatus.DOWN
    assert "db.internal" not in repr(report)


async def test_slow_check_times_out_as_down() -> None:
    """A hung dependency must not hang the probe."""
    registry = ReadinessRegistry(timeout_seconds=0.01)

    async def slow() -> None:
        await asyncio.sleep(5)

    registry.register("pinecone", slow)
    report = await registry.evaluate()

    assert report.ready is False
    assert report.checks[0].status is CheckStatus.DOWN


async def test_checks_are_reported_in_stable_order() -> None:
    registry = ReadinessRegistry()

    async def ok() -> None:
        return None

    for name in ("redis", "postgres", "storage"):
        registry.register(name, ok)
    report = await registry.evaluate()

    assert [c.name for c in report.checks] == ["postgres", "redis", "storage"]


async def test_one_failure_makes_the_whole_report_not_ready() -> None:
    registry = ReadinessRegistry()

    async def ok() -> None:
        return None

    async def broken() -> None:
        raise ConnectionError

    registry.register("postgres", ok)
    registry.register("redis", broken)
    report = await registry.evaluate()

    assert report.ready is False


def test_duplicate_registration_is_rejected() -> None:
    registry = ReadinessRegistry()

    async def ok() -> None:
        return None

    registry.register("postgres", ok)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("postgres", ok)
