"""Authentication schemas through the existing validation-error handler — ADR
0011 (C1 envelope, C5 input); Phase 2 finding #1; Stage 5 correction C1.

Probe routes defined only in this module accept each request model, so a 400
is rendered exactly as the auth endpoints will render it: the §9.2 envelope,
declared field names only, and never a submitted value. The app is built with
placeholder settings and never connects to PostgreSQL or Redis.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app
from app.schemas.auth import LoginRequest, RegisterRequest

SAFE_FIELDS = {"email", "password", "display_name", "body"}

_probe = APIRouter()


@_probe.post("/probe/register")
async def register(body: RegisterRequest) -> dict[str, str]:
    return {"email": body.email}


@_probe.post("/probe/login")
async def login(body: LoginRequest) -> dict[str, str]:
    return {"email": body.email}


@pytest.fixture
async def probe(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.include_router(_probe)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _password(length: int) -> str:
    return ("pw" + secrets.token_hex(length))[:length]


async def test_the_route_receives_only_the_trimmed_email(probe: AsyncClient) -> None:
    for path in ("/probe/register", "/probe/login"):
        response = await probe.post(
            path, json={"email": "  Reader@Example.ORG　", "password": _password(16)}
        )

        assert response.status_code == 200
        assert response.json() == {"email": "Reader@Example.ORG"}


_SHORT, _LONG = _password(11), _password(129)
_CASES: dict[str, tuple[str, dict[str, Any], list[dict[str, str]]]] = {
    "short-password": (
        "/probe/register",
        {"email": "a@b.co", "password": _SHORT},
        [{"field": "password", "issue": "must be at least 12 characters"}],
    ),
    "long-password": (
        "/probe/register",
        {"email": "a@b.co", "password": _LONG},
        [{"field": "password", "issue": "must be at most 128 characters"}],
    ),
    "empty-login-password": (
        "/probe/login",
        {"email": "a@b.co", "password": ""},
        [{"field": "password", "issue": "must be at least 1 characters"}],
    ),
    "non-string-password": (
        "/probe/login",
        {"email": "a@b.co", "password": 123456789012},
        [{"field": "password", "issue": "is not valid"}],
    ),
    "malformed-email": (
        "/probe/login",
        {"email": "reader at example.org", "password": _password(16)},
        [{"field": "email", "issue": "is not valid"}],
    ),
    "long-email": (
        "/probe/register",
        {"email": "a@" + "b" * 249 + ".org", "password": _password(16)},
        [{"field": "email", "issue": "must be at most 254 characters"}],
    ),
    "long-display-name": (
        "/probe/register",
        {"email": "a@b.co", "password": _password(16), "display_name": "n" * 65},
        [{"field": "display_name", "issue": "must be at most 64 characters"}],
    ),
    "missing-password": (
        "/probe/register",
        {"email": "a@b.co"},
        [{"field": "password", "issue": "is required"}],
    ),
    "unknown-field": (
        "/probe/register",
        {"email": "a@b.co", "password": _password(16), "<script>user_id": "x"},
        [{"field": "body", "issue": "contains a field that isn't allowed"}],
    ),
}


@pytest.mark.parametrize(("path", "body", "details"), _CASES.values(), ids=_CASES)
async def test_a_rejected_body_is_the_envelope_with_safe_details_only(
    probe: AsyncClient, path: str, body: dict[str, Any], details: list[dict[str, str]]
) -> None:
    response = await probe.post(path, json=body)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert error["details"] == details
    assert {detail["field"] for detail in error["details"]} <= SAFE_FIELDS
    for key, value in body.items():
        if key not in SAFE_FIELDS:
            assert key not in response.text  # an unknown field is never named
        if isinstance(value, str) and value not in ("", "x"):
            assert value not in response.text  # no submitted value is echoed


async def test_a_lone_surrogate_password_is_a_400_without_the_value(probe: AsyncClient) -> None:
    prefix = _password(12)
    raw = '{"email": "a@b.co", "password": "' + prefix + '\\ud800"}'

    response = await probe.post(
        "/probe/register", content=raw, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [{"field": "password", "issue": "is not valid"}]
    assert prefix not in response.text


async def test_every_detail_of_a_many_fault_body_names_a_declared_field(
    probe: AsyncClient,
) -> None:
    body = {"email": 5, "password": None, "display_name": "\x00", "extra_one": 1, "extra_two": 2}

    response = await probe.post("/probe/register", content=json.dumps(body))

    details = response.json()["error"]["details"]
    assert response.status_code == 400
    assert {detail["field"] for detail in details} <= SAFE_FIELDS
    assert "extra_one" not in response.text
    assert "extra_two" not in response.text
