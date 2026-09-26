"""Transport security and log hygiene — REQ-SEC-010, REQ-SEC-011, REQ-OBS-002,
REQ-OBS-003.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

import pytest
from fastapi import Response
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.request_context import REQUEST_ID_HEADER
from app.core.security import SECURITY_HEADERS
from app.main import create_app

LIVE = "/api/v1/health/live"
ALLOWED = "https://app.example.org"


@pytest.fixture
async def cors_client(settings: Settings) -> AsyncIterator[AsyncClient]:
    configured = settings.model_copy(update={"cors_allowed_origins": ALLOWED})
    transport = ASGITransport(app=create_app(configured))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _preflight(origin: str) -> dict[str, str]:
    return {"Origin": origin, "Access-Control-Request-Method": "GET"}


# ----------------------------------------------------------- security headers


@pytest.mark.parametrize(("method", "path"), [("GET", LIVE), ("GET", "/nowhere"), ("PUT", LIVE)])
async def test_security_headers_on_every_response(
    client: AsyncClient, method: str, path: str
) -> None:
    """REQ-SEC-011 — success and error responses alike."""
    response = await client.request(method, path)

    for name, value in SECURITY_HEADERS:
        assert response.headers[name] == value


async def test_security_headers_on_a_500(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/probe/crash")
    async def crash() -> None:
        raise RuntimeError("boom")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/probe/crash")

    assert response.status_code == 500
    for name, value in SECURITY_HEADERS:
        assert response.headers[name] == value


async def test_a_route_keeps_its_own_cache_policy(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/probe/cacheable")
    async def cacheable() -> Response:
        return Response(content=b"{}", headers={"Cache-Control": "max-age=60"})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/probe/cacheable")

    assert response.headers["Cache-Control"] == "max-age=60"


# ------------------------------------------------------------------------ CORS


async def test_no_origin_is_allowed_by_default(client: AsyncClient) -> None:
    """§0.4: no browser client, so the default allow-list is empty."""
    response = await client.get(LIVE, headers={"Origin": ALLOWED})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


async def test_rejected_preflight_is_the_error_envelope(client: AsyncClient) -> None:
    response = await client.options(LIVE, headers=_preflight("https://evil.example"))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert response.json()["error"]["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert "access-control-allow-origin" not in response.headers


async def test_configured_origin_is_allowed_without_credentials(
    cors_client: AsyncClient,
) -> None:
    response = await cors_client.get(LIVE, headers={"Origin": ALLOWED})

    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert "access-control-allow-credentials" not in response.headers
    assert REQUEST_ID_HEADER in response.headers["access-control-expose-headers"]


async def test_configured_origin_passes_preflight(cors_client: AsyncClient) -> None:
    response = await cors_client.options(LIVE, headers=_preflight(ALLOWED))

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED


async def test_other_origins_stay_blocked_when_one_is_configured(
    cors_client: AsyncClient,
) -> None:
    simple = await cors_client.get(LIVE, headers={"Origin": "https://evil.example"})
    preflight = await cors_client.options(LIVE, headers=_preflight("https://evil.example"))

    assert "access-control-allow-origin" not in simple.headers
    assert preflight.status_code == 400
    assert preflight.json()["error"]["code"] == "VALIDATION_FAILED"


# ---------------------------------------------------------------- log hygiene


async def test_access_log_line_has_the_required_fields(
    client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """REQ-OBS-002 — one JSON line per request, correlated by request id."""
    await client.get(LIVE, headers={REQUEST_ID_HEADER: "trace-log"})

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    access = next(line for line in lines if line["event"] == "http_request")
    assert access["request_id"] == "trace-log"
    assert access["module"] == "app.access"
    assert access["level"] == "INFO"
    assert access["status_code"] == 200
    assert access["method"] == "GET"
    assert access["path"] == LIVE
    assert access["error_code"] is None
    assert access["user_id_hash"] is None
    assert isinstance(access["latency_ms"], float)


async def test_headers_query_and_body_never_reach_the_log(
    client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """REQ-OBS-003 — no Authorization, cookie, query string or request body."""
    await client.post(
        f"{LIVE}?token=query-secret&q=my+constitutional+question",
        headers={
            "Authorization": "Bearer header-secret",
            "Cookie": "session=cookie-secret",
        },
        content=b'{"password": "body-secret"}',
    )

    out = capsys.readouterr().out
    access = next(
        json.loads(line) for line in out.splitlines() if json.loads(line)["module"] == "app.access"
    )
    assert access["path"] == LIVE
    assert access["status_code"] == 405
    assert access["error_code"] == "METHOD_NOT_ALLOWED"
    app_lines = "\n".join(line for line in out.splitlines() if '"module": "app.' in line)
    for secret in (
        "header-secret",
        "cookie-secret",
        "query-secret",
        "constitutional",
        "body-secret",
    ):
        assert secret not in app_lines


async def test_uvicorn_access_log_is_replaced(
    client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """Uvicorn's access line records the client address and full query string."""
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.info('%s - "GET %s HTTP/1.1" 200', "203.0.113.9:5000", "/x?token=abc")

    assert uvicorn_access.disabled
    assert not uvicorn_access.propagate
    assert "203.0.113.9" not in capsys.readouterr().out
