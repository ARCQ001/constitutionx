"""Framework 401/403 and bounded validation names, end to end — ADR 0011 (K2,
contract rules C5 and C8); Phase 2 findings #1 and #2; §9.2, §9.3, REQ-API-003.

Each test drives a real request through the full middleware stack. Probe routes
that exist only in this module produce failures no production route has yet.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from httpx import ASGITransport, AsyncClient, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=10)
    numbers: list[int] = Field(default_factory=list, max_length=2000)


_probe = APIRouter()
_bearer = HTTPBearer()


@_probe.get("/probe/http/{status}")
async def framework_error(status: int) -> None:
    offered = {"WWW-Authenticate": 'Basic realm="internal"'} if status == 401 else None
    raise HTTPException(status_code=status, detail="internal detail", headers=offered)


@_probe.get("/probe/bearer")
async def bearer(credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)]) -> None:
    raise AssertionError("never reached without credentials")


@_probe.post("/probe/strict")
async def strict(body: _Strict) -> dict[str, str]:
    return {"title": body.title}


@pytest.fixture
async def probe(settings: Settings) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(settings)
    app.include_router(_probe)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _assert_envelope(response: Response, status: int, code: str, message: str) -> None:
    """The §9.2 envelope, the request id and the security headers, nothing leaked."""
    assert response.status_code == status
    error = response.json()["error"]
    assert (error["code"], error["message"]) == (code, message)
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "internal detail" not in response.text


# ------------------------------------------------------ framework 401 / 403


async def test_a_framework_401_is_auth_token_invalid_with_bearer(probe: AsyncClient) -> None:
    response = await probe.get("/probe/http/401", headers={REQUEST_ID_HEADER: "trace-401"})

    _assert_envelope(response, 401, "AUTH_TOKEN_INVALID", "Please sign in to continue.")
    assert response.headers[REQUEST_ID_HEADER] == "trace-401"
    assert response.headers["WWW-Authenticate"] == "Bearer"  # never the framework's offer
    assert "realm" not in str(response.headers)


async def test_a_framework_403_is_forbidden_not_permitted(probe: AsyncClient) -> None:
    response = await probe.get("/probe/http/403")

    _assert_envelope(
        response, 403, "FORBIDDEN_NOT_PERMITTED", "You don't have permission to do that."
    )
    assert "WWW-Authenticate" not in response.headers


@pytest.mark.parametrize(
    "authorization", [None, "Basic dXNlcjpwYXNz", "Bearer "], ids=["none", "basic", "empty"]
)
async def test_fastapi_http_bearer_failures_are_auth_token_invalid(
    probe: AsyncClient, authorization: str | None
) -> None:
    """FastAPI's own security helper raises 401; it becomes the catalog code."""
    headers = {"Authorization": authorization} if authorization else {}

    response = await probe.get("/probe/bearer", headers=headers)

    _assert_envelope(response, 401, "AUTH_TOKEN_INVALID", "Please sign in to continue.")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("status", [402, 409, 418, 451, 500])
async def test_unmapped_framework_statuses_are_still_internal_errors(
    probe: AsyncClient, status: int
) -> None:
    """Application code raises AppError; any other framework status is a defect."""
    response = await probe.get(f"/probe/http/{status}")

    _assert_envelope(
        response, 500, "INTERNAL_ERROR", "Something went wrong on our side. Please try again."
    )


async def test_the_access_log_records_the_catalog_code(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    await probe.get("/probe/http/401")

    access = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("{") and '"event": "http_request"' in line
    ]
    assert [(e["status_code"], e["error_code"]) for e in access] == [(401, "AUTH_TOKEN_INVALID")]


# ------------------------------------------------ bounded validation names


def _unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex}"


@pytest.mark.parametrize(
    "name",
    [
        _unique("k") * 320,  # over 10 KB
        _unique("naïve_ключ_"),
        _unique("profile.password."),
        f"<script>alert('{uuid.uuid4().hex}')</script>",
        _unique("has space "),
        _unique("tidy_looking_"),
    ],
    ids=["10KB", "unicode", "dotted", "script-like", "space", "tidy"],
)
async def test_an_undeclared_field_is_never_reflected(probe: AsyncClient, name: str) -> None:
    response = await probe.post("/probe/strict", json={"title": "ok", name: 1})

    _assert_envelope(
        response, 400, "VALIDATION_FAILED", "Some of the information sent isn't valid."
    )
    assert response.json()["error"]["details"] == [
        {"field": "body", "issue": "contains a field that isn't allowed"}
    ]
    assert name not in response.text
    assert name[:40] not in response.text


async def test_no_more_than_20_details_are_returned(probe: AsyncClient) -> None:
    response = await probe.post("/probe/strict", json={"title": "ok", "numbers": ["x"] * 50})

    details = response.json()["error"]["details"]
    assert response.status_code == 400
    assert len(details) == 20
    assert details[0] == {"field": "numbers.0", "issue": "must be a whole number"}
    assert details[-1] == {"field": "numbers.19", "issue": "must be a whole number"}


async def test_an_index_beyond_999_names_only_the_list(probe: AsyncClient) -> None:
    numbers: list[object] = [0] * 1000 + ["x"]

    response = await probe.post("/probe/strict", json={"title": "ok", "numbers": numbers})

    assert response.json()["error"]["details"] == [
        {"field": "numbers", "issue": "must be a whole number"}
    ]
