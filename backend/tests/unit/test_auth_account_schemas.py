"""The account schemas — ADR 0011 (K1 "Fields" and the ``/auth/me`` contracts; C1,
C5, C9; D6, D7); Stage 8 decisions S8-D3 and S8-D8.

``UpdateProfileRequest`` changes only the fields sent, ``DeleteAccountRequest``
carries a password that is never trimmed or repeated, and ``DeletionRequested``
only carries the times the service computed. Every value here is synthetic and
built at run time. The HTTP tests use probe routes defined only in this module,
on an app that never connects to PostgreSQL or Redis, so a 400 is rendered
exactly as the ``/auth/me`` endpoints will render it.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient, Response
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings
from app.core.request_context import REQUEST_ID_HEADER
from app.main import create_app
from app.schemas.auth import (
    DISPLAY_NAME_MAX_LENGTH,
    PASSWORD_MAX_LENGTH,
    TIMEZONE_OFFSET_MAX,
    TIMEZONE_OFFSET_MIN,
    DeleteAccountRequest,
    DeletionRequested,
    UpdateProfileRequest,
)
from app.schemas.envelope import Envelope

TZ = "timezone_offset_minutes"
FORBIDDEN = ["email", "password", "status", "id", "user_id"]


def _password(length: int) -> str:
    """A synthetic password of exactly ``length`` characters."""
    return ("pw" + secrets.token_hex(length))[:length]


def _errors(model: type[BaseModel], data: dict[str, Any]) -> list[tuple[str, ...]]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    return [(*map(str, error["loc"]), error["type"]) for error in caught.value.errors()]


# ------------------------------------------------- UpdateProfileRequest


@pytest.mark.parametrize(
    ("data", "sent"),
    [
        ({"display_name": "Reader"}, {"display_name"}),
        ({TZ: 60}, {TZ}),
        ({"display_name": "Reader", TZ: -300}, {"display_name", TZ}),
    ],
    ids=["display-name-only", "timezone-only", "both"],
)
def test_only_the_fields_sent_are_marked_for_change(data: dict[str, Any], sent: set[str]) -> None:
    request = UpdateProfileRequest.model_validate(data)

    assert request.model_fields_set == sent
    assert request.model_dump(include=sent) == data


def test_a_null_display_name_is_sent_and_clears_the_name() -> None:
    request = UpdateProfileRequest.model_validate({"display_name": None})

    assert request.model_fields_set == {"display_name"}
    assert request.display_name is None


def test_an_empty_update_is_refused_as_a_whole() -> None:
    assert _errors(UpdateProfileRequest, {}) == [("value_error",)]


def test_a_display_name_is_trimmed_and_otherwise_kept() -> None:
    request = UpdateProfileRequest.model_validate({"display_name": "  Reader  Oneé  "})

    assert request.display_name == "Reader  Oneé"  # inner spacing and letters as sent


@pytest.mark.parametrize("name", ["n" * DISPLAY_NAME_MAX_LENGTH, "\U0001f4d6" * 64])
def test_a_display_name_of_64_code_points_is_accepted(name: str) -> None:
    assert UpdateProfileRequest.model_validate({"display_name": name}).display_name == name


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("", "string_too_short"),
        ("   ", "string_too_short"),
        ("\u3000\t ", "string_too_short"),
        ("n" * (DISPLAY_NAME_MAX_LENGTH + 1), "string_too_long"),
        ("Rea\x00der", "value_error"),
        ("Rea\tder", "value_error"),
        ("Rea\x7fder", "value_error"),
        ("Rea\x9bder", "value_error"),
        ("Reader\ud800", "value_error"),
        (42, "string_type"),
    ],
    ids=[
        "empty",
        "blank",
        "unicode-blank",
        "65",
        "nul",
        "tab",
        "del",
        "c1-control",
        "lone-surrogate",
        "not-a-string",
    ],
)
def test_an_unusable_display_name_is_refused(name: object, error: str) -> None:
    assert _errors(UpdateProfileRequest, {"display_name": name}) == [("display_name", error)]


@pytest.mark.parametrize("offset", [TIMEZONE_OFFSET_MIN, 0, 60, TIMEZONE_OFFSET_MAX])
def test_an_offset_in_range_is_accepted(offset: int) -> None:
    assert UpdateProfileRequest.model_validate({TZ: offset}).timezone_offset_minutes == offset


@pytest.mark.parametrize(
    ("offset", "error"),
    [
        (TIMEZONE_OFFSET_MIN - 1, "greater_than_equal"),
        (TIMEZONE_OFFSET_MAX + 1, "less_than_equal"),
        ("60", "int_type"),
        (60.5, "int_type"),
        (60.0, "int_type"),
        (True, "int_type"),
        (None, "int_type"),
        ([60], "int_type"),
    ],
    ids=["-721", "841", "string", "fraction", "float", "boolean", "null", "list"],
)
def test_an_offset_is_a_json_integer_in_range_and_never_coerced(offset: object, error: str) -> None:
    assert _errors(UpdateProfileRequest, {TZ: offset}) == [(TZ, error)]


@pytest.mark.parametrize(
    "raw", ['{"timezone_offset_minutes": "60"}', '{"timezone_offset_minutes": 6e1}']
)
def test_json_input_is_not_coerced_either(raw: str) -> None:
    with pytest.raises(ValidationError) as caught:
        UpdateProfileRequest.model_validate_json(raw)

    assert [error["type"] for error in caught.value.errors()] == ["int_type"]


@pytest.mark.parametrize("field", [*FORBIDDEN, "sub", "role", "deletion_requested_at"])
def test_a_field_that_is_not_editable_is_refused(field: str) -> None:
    errors = _errors(UpdateProfileRequest, {"display_name": "Reader", field: "x"})

    assert errors == [(field, "extra_forbidden")]


# ------------------------------------------------- DeleteAccountRequest


@pytest.mark.parametrize("length", [1, 16, PASSWORD_MAX_LENGTH], ids=["1", "16", "128"])
def test_a_password_of_1_to_128_characters_is_accepted(length: int) -> None:
    password = _password(length)

    request = DeleteAccountRequest.model_validate({"password": password})

    assert isinstance(request.password, SecretStr)
    assert request.password.get_secret_value() == password


def test_a_password_is_kept_exactly_as_sent() -> None:
    password = "  " + _password(12) + "\u00a0 "  # never trimmed or normalised

    request = DeleteAccountRequest.model_validate({"password": password})

    assert request.password.get_secret_value() == password


@pytest.mark.parametrize(
    ("password", "error"),
    [
        ("", "string_too_short"),
        (_password(PASSWORD_MAX_LENGTH + 1), "string_too_long"),
        (_password(12) + "\ud800", "value_error"),
        (123456789012, "string_type"),
        (None, "string_type"),
    ],
    ids=["empty", "129", "lone-surrogate", "number", "null"],
)
def test_an_unusable_password_is_refused(password: object, error: str) -> None:
    assert _errors(DeleteAccountRequest, {"password": password}) == [("password", error)]


def test_the_password_is_required() -> None:
    assert _errors(DeleteAccountRequest, {}) == [("password", "missing")]


@pytest.mark.parametrize("field", ["confirm_password", "email", "user_id", "id", "account_id"])
def test_nothing_but_the_password_is_accepted(field: str) -> None:
    errors = _errors(DeleteAccountRequest, {"password": _password(16), field: "x"})

    assert errors == [(field, "extra_forbidden")]


def test_the_password_is_masked_everywhere_but_get_secret_value() -> None:
    password = _password(24)
    request = DeleteAccountRequest.model_validate({"password": password})

    for rendered in (
        repr(request),
        str(request),
        request.model_dump_json(),
        str(request.password),
        repr(request.password),
    ):
        assert password not in rendered


def test_a_validation_error_never_repeats_the_password() -> None:
    password = _password(40)
    with pytest.raises(ValidationError) as caught:
        DeleteAccountRequest.model_validate({"password": password + "\ud800", "surplus": password})

    assert password not in str(caught.value)
    assert password not in repr(caught.value)


# ---------------------------------------------------- DeletionRequested

_AT = datetime(2026, 10, 1, 9, 30, 15, 987_654, tzinfo=UTC)
_PURGE = _AT + timedelta(days=30)  # computed by the caller; the model only carries it


def test_the_receipt_carries_the_status_and_both_times() -> None:
    receipt = DeletionRequested(deletion_requested_at=_AT, purge_after=_PURGE)

    assert receipt.status == "deletion_requested"
    assert receipt.model_dump(mode="json") == {
        "status": "deletion_requested",
        "deletion_requested_at": "2026-10-01T09:30:15Z",  # whole seconds, truncated
        "purge_after": "2026-10-31T09:30:15Z",
    }


def test_an_aware_time_in_another_zone_is_rendered_in_utc() -> None:
    india = timezone(timedelta(hours=5, minutes=30))
    receipt = DeletionRequested(
        deletion_requested_at=_AT.astimezone(india), purge_after=_PURGE.astimezone(india)
    )

    rendered = receipt.model_dump(mode="json")
    assert rendered["deletion_requested_at"] == "2026-10-01T09:30:15Z"
    assert rendered["purge_after"] == "2026-10-31T09:30:15Z"


def test_the_times_are_kept_unchanged_on_the_model() -> None:
    receipt = DeletionRequested(deletion_requested_at=_AT, purge_after=_PURGE)

    assert (receipt.deletion_requested_at, receipt.purge_after) == (_AT, _PURGE)


@pytest.mark.parametrize("field", ["deletion_requested_at", "purge_after"])
def test_a_naive_time_is_refused(field: str) -> None:
    data: dict[str, Any] = {"deletion_requested_at": _AT, "purge_after": _PURGE}
    data[field] = data[field].replace(tzinfo=None)

    assert _errors(DeletionRequested, data) == [(field, "timezone_aware")]


def test_both_times_must_be_supplied() -> None:
    assert _errors(DeletionRequested, {"deletion_requested_at": _AT}) == [
        ("purge_after", "missing")
    ]


@pytest.mark.parametrize("status", ["active", "disabled", "deleted", "", None])
def test_the_status_can_only_be_deletion_requested(status: object) -> None:
    data = {"status": status, "deletion_requested_at": _AT, "purge_after": _PURGE}

    assert _errors(DeletionRequested, data) == [("status", "literal_error")]


def test_the_receipt_accepts_no_other_field() -> None:
    data = {"deletion_requested_at": _AT, "purge_after": _PURGE, "user_id": "x"}

    assert _errors(DeletionRequested, data) == [("user_id", "extra_forbidden")]


def test_the_receipt_is_sent_inside_the_success_envelope() -> None:
    receipt = DeletionRequested(deletion_requested_at=_AT, purge_after=_PURGE)

    assert Envelope(data=receipt).model_dump(mode="json") == {
        "data": receipt.model_dump(mode="json"),
        "meta": {},
    }


# -------------------------------------------- through the error handler

_probe = APIRouter()


@_probe.patch("/probe/me")
async def update_profile(body: UpdateProfileRequest) -> dict[str, Any]:
    return {"sent": sorted(body.model_fields_set), **body.model_dump(include=body.model_fields_set)}


@_probe.delete("/probe/me")
async def delete_account(body: DeleteAccountRequest) -> dict[str, int]:
    return {"length": len(body.password.get_secret_value())}


@pytest.fixture
async def probe(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.include_router(_probe)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _words(response: Response) -> list[str]:
    """Every word of the response, so a field name is matched whole."""
    return re.findall(r"[A-Za-z_<>]+", response.text)


def _assert_rejected(response: Response, details: list[dict[str, str]]) -> None:
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert error["details"] == details
    assert "WWW-Authenticate" not in response.headers


async def test_the_route_receives_only_the_fields_sent(probe: AsyncClient) -> None:
    response = await probe.patch("/probe/me", json={"display_name": "  Reader  "})

    assert response.status_code == 200
    assert response.json() == {"sent": ["display_name"], "display_name": "Reader"}


async def test_the_route_receives_the_password_unchanged(probe: AsyncClient) -> None:
    password = " " + _password(14) + " "

    response = await probe.request("DELETE", "/probe/me", json={"password": password})

    assert response.status_code == 200
    assert response.json() == {"length": len(password)}


_PROFILE_REJECTED: dict[str, tuple[Any, list[dict[str, str]]]] = {
    "empty": ({}, [{"field": "body", "issue": "is not valid"}]),
    "blank-name": (
        {"display_name": "   "},
        [{"field": "display_name", "issue": "must be at least 1 characters"}],
    ),
    "long-name": (
        {"display_name": "n" * 65},
        [{"field": "display_name", "issue": "must be at most 64 characters"}],
    ),
    "control-name": (
        {"display_name": "Rea\x00der"},
        [{"field": "display_name", "issue": "is not valid"}],
    ),
    "below-range": ({TZ: -721}, [{"field": TZ, "issue": "must be ≥ -720"}]),
    "above-range": ({TZ: 841}, [{"field": TZ, "issue": "must be ≤ 840"}]),
    "string-offset": ({TZ: "60"}, [{"field": TZ, "issue": "must be a whole number"}]),
    "fraction-offset": ({TZ: 60.5}, [{"field": TZ, "issue": "must be a whole number"}]),
    "boolean-offset": ({TZ: True}, [{"field": TZ, "issue": "must be a whole number"}]),
    "null-offset": ({TZ: None}, [{"field": TZ, "issue": "must be a whole number"}]),
    "array-body": ([{"display_name": "Reader"}], [{"field": "body", "issue": "is not valid"}]),
}


@pytest.mark.parametrize(("body", "details"), _PROFILE_REJECTED.values(), ids=_PROFILE_REJECTED)
async def test_a_rejected_update_is_the_envelope_with_safe_details_only(
    probe: AsyncClient, body: Any, details: list[dict[str, str]]
) -> None:
    _assert_rejected(await probe.patch("/probe/me", json=body), details)


@pytest.mark.parametrize("field", [*FORBIDDEN, "<script>role", "nickname"])
async def test_a_forbidden_field_is_neither_named_nor_echoed(
    probe: AsyncClient, field: str
) -> None:
    value = "v" + secrets.token_hex(12)

    response = await probe.patch("/probe/me", json={"display_name": "Reader", field: value})

    _assert_rejected(response, [{"field": "body", "issue": "contains a field that isn't allowed"}])
    assert field not in _words(response)  # whole words: "id" is part of "request_id"
    assert value not in response.text


async def test_many_forbidden_fields_are_reported_without_any_name(probe: AsyncClient) -> None:
    values = {field: "v" + secrets.token_hex(12) for field in FORBIDDEN}

    response = await probe.patch("/probe/me", json=values)

    details = response.json()["error"]["details"]
    assert response.status_code == 400
    assert {detail["field"] for detail in details} == {"body"}
    for field, value in values.items():
        assert field not in _words(response)
        assert value not in response.text


@pytest.mark.parametrize(
    ("content", "details"),
    [
        ('{"display_name": ', [{"field": "body", "issue": "is not valid JSON"}]),
        ("", [{"field": "body", "issue": "is required"}]),
    ],
    ids=["malformed-json", "no-body"],
)
async def test_a_malformed_body_is_the_existing_envelope(
    probe: AsyncClient, content: str, details: list[dict[str, str]]
) -> None:
    response = await probe.patch(
        "/probe/me", content=content, headers={"Content-Type": "application/json"}
    )

    _assert_rejected(response, details)


_DELETE_REJECTED: dict[str, tuple[dict[str, Any], list[dict[str, str]]]] = {
    "empty": ({"password": ""}, [{"field": "password", "issue": "must be at least 1 characters"}]),
    "129": (
        {"password": _password(PASSWORD_MAX_LENGTH + 1)},
        [{"field": "password", "issue": "must be at most 128 characters"}],
    ),
    "missing": ({}, [{"field": "password", "issue": "is required"}]),
    "not-a-string": ({"password": 123456789012}, [{"field": "password", "issue": "is not valid"}]),
    "extra-field": (
        {"password": _password(16), "confirm_password": _password(16)},
        [{"field": "body", "issue": "contains a field that isn't allowed"}],
    ),
}


@pytest.mark.parametrize(("body", "details"), _DELETE_REJECTED.values(), ids=_DELETE_REJECTED)
async def test_a_rejected_deletion_body_never_echoes_a_password(
    probe: AsyncClient, body: dict[str, Any], details: list[dict[str, str]]
) -> None:
    response = await probe.request("DELETE", "/probe/me", json=body)

    _assert_rejected(response, details)
    assert '"confirm_password"' not in response.text
    for value in body.values():
        if isinstance(value, str) and value:
            assert value not in response.text


async def test_a_lone_surrogate_password_is_a_400_without_the_value(probe: AsyncClient) -> None:
    prefix = _password(16)
    raw = '{"password": "' + prefix + '\\ud800"}'

    response = await probe.request(
        "DELETE", "/probe/me", content=raw, headers={"Content-Type": "application/json"}
    )

    _assert_rejected(response, [{"field": "password", "issue": "is not valid"}])
    assert prefix not in response.text
