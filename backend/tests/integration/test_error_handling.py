"""Error taxonomy end to end — §9.2 (REQ-API-002), §9.3 (REQ-API-004),
REQ-API-003, REQ-ERR-002, §9.1 (REQ-API-001), §9.4 (REQ-API-006).

Each test drives a real request through the full middleware stack and checks
the exact envelope a client receives. Probe routes that exist only in this test
module exercise failures no production route can yet produce.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams, page_params
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app

ERROR_KEYS = {"code", "message", "request_id", "details"}


class _Submission(BaseModel):
    title: str = Field(max_length=10)
    rating: int = Field(ge=1, le=5)


_probe = APIRouter()


@_probe.get("/probe/crash")
async def crash() -> None:
    raise RuntimeError("password=hunter2 at /srv/app/internal.py line 42")


@_probe.get("/probe/crash-sync")
def crash_sync() -> None:
    raise ValueError("SELECT * FROM users WHERE email='a@b.example'")


@_probe.get("/probe/conflict")
async def conflict() -> None:
    raise AppError(ErrorCode.CONFLICT_INVALID_TRANSITION)


@_probe.get("/probe/limited")
async def limited() -> None:
    raise AppError(ErrorCode.RATE_LIMITED, headers={"Retry-After": "30"})


@_probe.get("/probe/teapot")
async def teapot() -> None:
    raise HTTPException(status_code=418, detail="internal detail")


@_probe.get("/probe/bad-body")
async def bad_body() -> None:
    raise HTTPException(status_code=400, detail="There was an error parsing the body")


@_probe.get("/probe/page")
async def page(params: Annotated[PageParams, Depends(page_params)]) -> dict[str, int]:
    return {"offset": params.offset, "limit": params.limit}


@_probe.post("/probe/submit")
async def submit(body: _Submission) -> dict[str, str]:
    return {"title": body.title}


@_probe.get("/probe/stream-fails")
async def stream_fails() -> StreamingResponse:
    async def chunks() -> AsyncIterator[bytes]:
        yield b"partial"
        raise RuntimeError("mid-stream failure")

    return StreamingResponse(chunks())


def _probe_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    app.include_router(_probe)
    return app


@pytest.fixture
async def probe(settings: Settings) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=_probe_app(settings))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _log_lines(output: str) -> Iterator[dict[str, object]]:
    for line in output.splitlines():
        if line.startswith("{"):
            yield json.loads(line)


# ------------------------------------------------------------- envelope shape


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/api/v1/nowhere", 404),
        ("POST", "/api/v1/health/live", 405),
        ("GET", "/probe/page?page=0", 400),
        ("GET", "/probe/crash", 500),
        ("GET", "/probe/conflict", 409),
    ],
)
async def test_every_error_is_the_error_envelope(
    probe: AsyncClient, method: str, path: str, status: int
) -> None:
    """REQ-API-002: one error shape, and the body id equals the header id."""
    response = await probe.request(method, path)

    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == ERROR_KEYS
    assert body["error"]["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert "detail" not in body


# ------------------------------------------ inbound request id (PR #4 review B2)
#
# The accepted set is exactly ASCII [A-Za-z0-9-_.], 1-64 characters. Anything
# else is replaced by a fresh UUIDv4. Header values are sent as raw bytes, as a
# client would put them on the wire; the server decodes them as Latin-1.

_ACCEPTED_IDS = {
    "ascii": b"abc123",
    "mixed-ascii": b"Req_2026.09-26_Ab9",
    "max-length": b"x" * 64,
}
_REPLACED_IDS = {
    "latin-1-letter": "abcé".encode("latin-1"),
    "unicode-alnum": "ªµ²".encode("latin-1"),
    "utf-8-letter": "abcé".encode(),
    "control-char": b"abc\x01def",
    "delete-char": b"abc\x7fdef",
    "oversized": b"x" * 65,
}


async def _id_everywhere(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str], inbound: bytes
) -> tuple[str, str, object]:
    """The request id as the header, the error body and the access log report it."""
    response = await probe.get("/api/v1/nowhere", headers={REQUEST_ID_HEADER.encode(): inbound})
    access = next(
        line for line in _log_lines(capsys.readouterr().out) if line["event"] == "http_request"
    )
    return (
        response.headers[REQUEST_ID_HEADER],
        response.json()["error"]["request_id"],
        access["request_id"],
    )


@pytest.mark.parametrize("inbound", _ACCEPTED_IDS.values(), ids=_ACCEPTED_IDS)
async def test_ascii_request_id_is_kept_in_header_body_and_log(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str], inbound: bytes
) -> None:
    header, body, logged = await _id_everywhere(probe, capsys, inbound)

    assert header == body == logged == inbound.decode("ascii")


@pytest.mark.parametrize("inbound", _REPLACED_IDS.values(), ids=_REPLACED_IDS)
async def test_non_ascii_control_or_oversized_request_id_is_replaced(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str], inbound: bytes
) -> None:
    header, body, logged = await _id_everywhere(probe, capsys, inbound)

    assert uuid.UUID(header).version == 4
    assert header.encode("latin-1") != inbound
    assert header == body == logged


# ---------------------------------------------------------- validation (400)


async def test_out_of_range_page_size_matches_the_spec_example(probe: AsyncClient) -> None:
    """§9.2's own example: ``page_size`` over the maximum is a 400 with details."""
    response = await probe.get("/probe/page?page_size=987654", headers={REQUEST_ID_HEADER: "v-1"})

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "VALIDATION_FAILED",
            "message": "Some of the information sent isn't valid.",
            "request_id": "v-1",
            "details": [{"field": "page_size", "issue": "must be ≤ 100"}],
        }
    }
    assert "987654" not in response.text  # the rejected input is never echoed


async def test_pagination_defaults_and_bounds(probe: AsyncClient) -> None:
    """REQ-API-006: default 20, page 1; ``page`` below 1 is rejected."""
    assert (await probe.get("/probe/page")).json() == {"offset": 0, "limit": 20}
    assert (await probe.get("/probe/page?page=3&page_size=100")).json() == {
        "offset": 200,
        "limit": 100,
    }
    below = await probe.get("/probe/page?page=0")
    assert below.json()["error"]["details"] == [{"field": "page", "issue": "must be ≥ 1"}]


async def test_non_numeric_query_value_is_a_validation_error(probe: AsyncClient) -> None:
    response = await probe.get("/probe/page?page=abc<script>")

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [
        {"field": "page", "issue": "must be a whole number"}
    ]
    assert "<script>" not in response.text


async def test_invalid_body_fields_are_listed_without_their_values(probe: AsyncClient) -> None:
    response = await probe.post(
        "/probe/submit", json={"title": "far-too-long-title-secret", "rating": 9}
    )

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [
        {"field": "title", "issue": "must be at most 10 characters"},
        {"field": "rating", "issue": "must be ≤ 5"},
    ]
    assert "far-too-long-title-secret" not in response.text


async def test_missing_body_field_is_required(probe: AsyncClient) -> None:
    response = await probe.post("/probe/submit", json={"title": "ok"})

    assert response.json()["error"]["details"] == [{"field": "rating", "issue": "is required"}]


async def test_malformed_json_is_a_validation_error(probe: AsyncClient) -> None:
    response = await probe.post(
        "/probe/submit",
        content=b'{"title": "x", "rating": ',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert response.json()["error"]["details"] == [{"field": "body", "issue": "is not valid JSON"}]


async def test_framework_400_is_a_validation_error(probe: AsyncClient) -> None:
    response = await probe.get("/probe/bad-body")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "parsing" not in response.text


# ----------------------------------------------------------- routing (404/405)


async def test_unknown_route_is_resource_not_found(probe: AsyncClient) -> None:
    response = await probe.get("/api/v1/nowhere")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert response.json()["error"]["message"] == "We couldn't find what you were looking for."


async def test_wrong_method_is_405_with_allow(probe: AsyncClient) -> None:
    """HTTP 405 is kept, not folded into 404; §9.3 has no 405 row (a recorded gap)."""
    response = await probe.post("/api/v1/health/live")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert response.json()["error"]["message"] == "That action isn't supported here."
    assert "GET" in response.headers["Allow"]


# ------------------------------------------------------ application errors


async def test_app_error_uses_the_catalog_status_and_message(probe: AsyncClient) -> None:
    response = await probe.get("/probe/conflict")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_INVALID_TRANSITION"
    assert response.json()["error"]["message"] == "That option isn't available at this step."
    assert response.json()["error"]["details"] == []


async def test_app_error_headers_reach_the_client(probe: AsyncClient) -> None:
    """RATE_LIMITED carries Retry-After (§9.3). Rate limiting itself is Phase 4."""
    response = await probe.get("/probe/limited")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"


async def test_unmapped_http_exception_is_an_internal_error(probe: AsyncClient) -> None:
    response = await probe.get("/probe/teapot")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "internal detail" not in response.text


# ------------------------------------------------------------ crashes (500)


@pytest.mark.parametrize("path", ["/probe/crash", "/probe/crash-sync"])
async def test_crash_is_internal_error_with_the_request_id(
    probe: AsyncClient, path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The Phase 1 defect: a 500 had no X-Request-ID and an empty id in the body."""
    response = await probe.get(path, headers={REQUEST_ID_HEADER: "trace-500"})

    assert response.status_code == 500
    assert response.headers[REQUEST_ID_HEADER] == "trace-500"
    assert response.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "Something went wrong on our side. Please try again.",
            "request_id": "trace-500",
            "details": [],
        }
    }
    lines = list(_log_lines(capsys.readouterr().out))
    crash = next(line for line in lines if line["event"] == "unhandled_exception")
    assert crash["request_id"] == "trace-500"
    assert crash["exc_type"] in {"RuntimeError", "ValueError"}
    access = next(line for line in lines if line["event"] == "http_request")
    assert access["status_code"] == 500
    assert access["error_code"] == "INTERNAL_ERROR"


async def test_crash_leaks_nothing_to_client_or_log(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """REQ-API-003 / REQ-ERR-002 / REQ-OBS-003."""
    client_text = (await probe.get("/probe/crash")).text
    client_text += (await probe.get("/probe/crash-sync")).text
    log_text = capsys.readouterr().out

    for leak in ("hunter2", "internal.py", "line 42", "Traceback", "SELECT", "a@b.example"):
        assert leak not in client_text
        assert leak not in log_text
    for leak in ("RuntimeError", "ValueError"):
        assert leak not in client_text


async def test_failure_after_the_response_started_is_not_masked(probe: AsyncClient) -> None:
    """Once bytes are on the wire a clean 500 is impossible; the error propagates."""
    with pytest.raises(RuntimeError, match="mid-stream failure"):
        await probe.get("/probe/stream-fails")
