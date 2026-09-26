"""Health endpoint tests — §9.7 (REQ-API-012), §9.2 (REQ-API-002), REQ-OBS-005.

These cover the Phase 0 exit gate in §42 (``/health/live`` green) and the Phase 2
envelope decisions: success ``meta`` does not repeat the request id (it is in
the ``X-Request-ID`` header), and a failed readiness check is the §9.2 error
envelope with code ``UPSTREAM_UNAVAILABLE``.
"""

from __future__ import annotations

from httpx import AsyncClient

from app.core.readiness import ReadinessRegistry
from app.core.request_context import REQUEST_ID_HEADER

LIVE = "/api/v1/health/live"
READY = "/api/v1/health/ready"


async def test_liveness_returns_envelope(client: AsyncClient) -> None:
    response = await client.get(LIVE)

    assert response.status_code == 200
    body = response.json()
    assert body == {"data": {"status": "alive"}, "meta": {}}


async def test_readiness_is_ready_with_no_dependencies(
    client: AsyncClient, readiness_registry: ReadinessRegistry
) -> None:
    response = await client.get(READY)

    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ready", "checks": []}, "meta": {}}


async def test_readiness_lists_checks_that_are_up(
    client: AsyncClient, readiness_registry: ReadinessRegistry
) -> None:
    async def healthy() -> None:
        return None

    readiness_registry.register("postgres", healthy)
    response = await client.get(READY)

    assert response.status_code == 200
    assert response.json()["data"]["checks"] == [{"name": "postgres", "status": "up"}]


async def test_readiness_returns_503_when_a_dependency_is_down(
    client: AsyncClient, readiness_registry: ReadinessRegistry
) -> None:
    """REQ-API-004: a dependency outage is 503 UPSTREAM_UNAVAILABLE in the error envelope.

    Every check is listed in ``details`` — up and down — so the probe keeps
    reporting which dependency failed.
    """

    async def broken() -> None:
        raise ConnectionError("password=hunter2 host=db.internal")

    async def healthy() -> None:
        return None

    readiness_registry.register("postgres", broken)
    readiness_registry.register("cache", healthy)
    response = await client.get(READY, headers={REQUEST_ID_HEADER: "trace-503"})

    assert response.status_code == 503
    assert response.headers[REQUEST_ID_HEADER] == "trace-503"
    assert response.json() == {
        "error": {
            "code": "UPSTREAM_UNAVAILABLE",
            "message": (
                "The learning service is temporarily unavailable. Please try again shortly."
            ),
            "request_id": "trace-503",
            "details": [
                {"field": "cache", "issue": "up"},
                {"field": "postgres", "issue": "down"},
            ],
        }
    }


async def test_readiness_never_leaks_provider_detail(
    client: AsyncClient, readiness_registry: ReadinessRegistry
) -> None:
    """REQ-OBS-005 / REQ-API-003: no credential, host or driver text in the body."""

    async def broken() -> None:
        raise ConnectionError("password=hunter2 host=db.internal:5432")

    readiness_registry.register("postgres", broken)
    body = (await client.get(READY)).text

    for leak in ("hunter2", "db.internal", "5432", "ConnectionError", "Traceback"):
        assert leak not in body


async def test_request_id_is_assigned_when_absent(client: AsyncClient) -> None:
    """§9.1: every request is assigned an id and it is echoed back."""
    response = await client.get(LIVE)

    assert len(response.headers[REQUEST_ID_HEADER]) == 36


async def test_request_id_is_echoed_when_supplied(client: AsyncClient) -> None:
    response = await client.get(LIVE, headers={REQUEST_ID_HEADER: "abc-123"})

    assert response.headers[REQUEST_ID_HEADER] == "abc-123"


async def test_hostile_request_id_is_replaced(client: AsyncClient) -> None:
    """REQ-SEC-012: an inbound id is untrusted input; it cannot forge a log line."""
    response = await client.get(LIVE, headers={REQUEST_ID_HEADER: "a b\nlevel=ERROR"})

    echoed = response.headers[REQUEST_ID_HEADER]
    assert "\n" not in echoed
    assert echoed != "a b\nlevel=ERROR"


async def test_oversized_request_id_is_replaced(client: AsyncClient) -> None:
    response = await client.get(LIVE, headers={REQUEST_ID_HEADER: "x" * 200})

    assert len(response.headers[REQUEST_ID_HEADER]) == 36


async def test_readiness_reports_the_request_id_in_the_header_only(
    client: AsyncClient, readiness_registry: ReadinessRegistry
) -> None:
    """Success ``meta`` does not repeat the id; the ``X-Request-ID`` header carries it."""
    response = await client.get(READY, headers={REQUEST_ID_HEADER: "trace-1"})

    assert response.headers[REQUEST_ID_HEADER] == "trace-1"
    assert response.json()["meta"] == {}


async def test_unregistered_route_is_404(client: AsyncClient) -> None:
    """REQ-AGT-013 / REQ-API-012: nothing outside the registry is served."""
    assert (await client.get("/health/live")).status_code == 404
    assert (await client.get("/api/v1/health")).status_code == 404
