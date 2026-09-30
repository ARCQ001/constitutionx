"""The refresh request schema — ADR 0011 (K1 "Fields": ``refresh_token`` is a
string of 1–2,048 characters; C5 input); Stage 6 decision S6-D1.

``refresh_token`` is a credential: a ``SecretStr``, never trimmed, required to
be encodable as UTF-8, and never repeated in a repr or an error. Tokens here
are synthetic, built at run time; none is signed. The HTTP tests use a probe
route defined only in this module, on an app that never connects to
PostgreSQL or Redis.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app
from app.schemas.auth import REFRESH_TOKEN_MAX_LENGTH, RefreshRequest

FIELD = "refresh_token"


def _token(length: int) -> str:
    """A synthetic token of exactly ``length`` characters (not a real JWT)."""
    return ("rt" + secrets.token_hex(length))[:length]


def _errors(data: dict[str, Any]) -> list[tuple[str, ...]]:
    with pytest.raises(ValidationError) as caught:
        RefreshRequest.model_validate(data)
    return [(*map(str, error["loc"]), error["type"]) for error in caught.value.errors()]


# ------------------------------------------------------------------- model


def test_a_token_is_accepted_exactly_as_sent() -> None:
    token = "  " + _token(40) + "  "  # never trimmed: a credential is compared as is

    request = RefreshRequest.model_validate({FIELD: token})

    assert isinstance(request.refresh_token, SecretStr)
    assert request.refresh_token.get_secret_value() == token


@pytest.mark.parametrize("length", [1, REFRESH_TOKEN_MAX_LENGTH], ids=["1", "2048"])
def test_lengths_at_the_limits_are_accepted(length: int) -> None:
    token = _token(length)

    assert RefreshRequest.model_validate({FIELD: token}).refresh_token.get_secret_value() == token


@pytest.mark.parametrize(
    ("length", "error"),
    [(0, "string_too_short"), (REFRESH_TOKEN_MAX_LENGTH + 1, "string_too_long")],
    ids=["empty", "2049"],
)
def test_lengths_outside_the_limits_are_rejected(length: int, error: str) -> None:
    assert _errors({FIELD: _token(length)}) == [(FIELD, error)]


def test_length_counts_code_points() -> None:
    emoji = "\U0001f511"  # one code point, four UTF-8 bytes

    RefreshRequest.model_validate({FIELD: emoji * REFRESH_TOKEN_MAX_LENGTH})
    assert _errors({FIELD: emoji * (REFRESH_TOKEN_MAX_LENGTH + 1)}) == [(FIELD, "string_too_long")]


def test_a_lone_surrogate_is_rejected() -> None:
    assert _errors({FIELD: _token(20) + "\ud800"}) == [(FIELD, "value_error")]


@pytest.mark.parametrize("value", [123, None, [_token(8)], {"jwt": _token(8)}, True])
def test_a_non_string_token_is_rejected(value: object) -> None:
    assert _errors({FIELD: value}) == [(FIELD, "string_type")]


def test_the_token_is_required() -> None:
    assert _errors({}) == [(FIELD, "missing")]


@pytest.mark.parametrize("extra", ["access_token", "sub", "user_id", "jti", "grant_type"])
def test_unknown_fields_are_rejected(extra: str) -> None:
    assert _errors({FIELD: _token(20), extra: "x"}) == [(extra, "extra_forbidden")]


def test_the_token_is_masked_everywhere_but_get_secret_value() -> None:
    token = _token(64)
    request = RefreshRequest.model_validate({FIELD: token})

    for rendered in (
        repr(request),
        str(request),
        request.model_dump_json(),
        str(request.refresh_token),
    ):
        assert token not in rendered


def test_a_validation_error_never_repeats_the_token() -> None:
    token = _token(40) + "\ud800"
    with pytest.raises(ValidationError) as caught:
        RefreshRequest.model_validate({FIELD: token, "surplus": token})

    assert token[:40] not in str(caught.value)
    assert token[:40] not in repr(caught.value)


# ------------------------------------------------ through the error handler

_probe = APIRouter()


@_probe.post("/probe/refresh")
async def refresh(body: RefreshRequest) -> dict[str, int]:
    return {"length": len(body.refresh_token.get_secret_value())}


@pytest.fixture
async def probe(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.include_router(_probe)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_the_route_receives_the_token_unchanged(probe: AsyncClient) -> None:
    token = " " + _token(30) + " "

    response = await probe.post("/probe/refresh", json={FIELD: token})

    assert response.status_code == 200
    assert response.json() == {"length": len(token)}


_REJECTED: dict[str, tuple[dict[str, Any], list[dict[str, str]]]] = {
    "empty": ({FIELD: ""}, [{"field": FIELD, "issue": "must be at least 1 characters"}]),
    "too-long": (
        {FIELD: _token(REFRESH_TOKEN_MAX_LENGTH + 1)},
        [{"field": FIELD, "issue": "must be at most 2048 characters"}],
    ),
    "not-a-string": ({FIELD: 42}, [{"field": FIELD, "issue": "is not valid"}]),
    "missing": ({}, [{"field": FIELD, "issue": "is required"}]),
    "unknown-field": (
        {FIELD: _token(20), "<script>sub": _token(12)},
        [{"field": "body", "issue": "contains a field that isn't allowed"}],
    ),
}


@pytest.mark.parametrize(("body", "details"), _REJECTED.values(), ids=_REJECTED)
async def test_a_rejected_body_is_the_envelope_without_any_value(
    probe: AsyncClient, body: dict[str, Any], details: list[dict[str, str]]
) -> None:
    response = await probe.post("/probe/refresh", json=body)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert error["details"] == details
    assert "WWW-Authenticate" not in response.headers
    for key, value in body.items():
        if key != FIELD:
            assert key not in response.text  # an unknown field is never named
        if isinstance(value, str) and value:
            assert value not in response.text  # no submitted value is echoed


async def test_a_lone_surrogate_token_is_a_400_without_the_value(probe: AsyncClient) -> None:
    prefix = _token(24)
    raw = '{"' + FIELD + '": "' + prefix + '\\ud800"}'

    response = await probe.post(
        "/probe/refresh", content=raw, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json()["error"]["details"] == [{"field": FIELD, "issue": "is not valid"}]
    assert prefix not in response.text
