"""Authentication schemas — ADR 0011 (K1 "Fields", C5, C9); Stage 5 decisions
S5-D4 to S5-D6 and correction C1.

Every value is synthetic. Passwords are built at run time, so no literal here
looks like a credential to a secret scanner.
"""

from __future__ import annotations

import secrets
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import BaseModel, SecretStr, ValidationError

from app.schemas.auth import LoginRequest, RegisterRequest, TokenPair, UserProfile

EMAIL = "Reader@Example.ORG"


def _password(length: int) -> str:
    """A synthetic password of exactly ``length`` code points."""
    return ("pw" + secrets.token_hex(length))[:length]


def _register(**fields: Any) -> RegisterRequest:
    return RegisterRequest.model_validate({"email": EMAIL, "password": _password(16), **fields})


def _login(**fields: Any) -> LoginRequest:
    return LoginRequest.model_validate({"email": EMAIL, "password": _password(16), **fields})


def _error_types(model: type[BaseModel], data: dict[str, Any]) -> list[tuple[str, ...]]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    return [(*map(str, error["loc"]), error["type"]) for error in caught.value.errors()]


def _email_error(email: object) -> list[tuple[str, ...]]:
    return _error_types(RegisterRequest, {"email": email, "password": _password(16)})


# --------------------------------------------------------------- valid input


def test_a_valid_registration() -> None:
    password = _password(20)

    request = RegisterRequest.model_validate(
        {"email": EMAIL, "password": password, "display_name": "Asha"}
    )

    assert request.email == EMAIL
    assert isinstance(request.password, SecretStr)
    assert request.password.get_secret_value() == password
    assert request.display_name == "Asha"


def test_a_valid_login() -> None:
    password = _password(1)

    request = LoginRequest.model_validate({"email": EMAIL, "password": password})

    assert (request.email, request.password.get_secret_value()) == (EMAIL, password)


@pytest.mark.parametrize("model", [RegisterRequest, LoginRequest])
@pytest.mark.parametrize("extra", ["id", "user_id", "status", "password_hash", "role"])
def test_unknown_fields_are_rejected(model: type[BaseModel], extra: str) -> None:
    data = {"email": EMAIL, "password": _password(16), extra: "x"}

    assert _error_types(model, data) == [(extra, "extra_forbidden")]


# ------------------------------------------------------------------ password


@pytest.mark.parametrize(
    ("model", "length", "error"),
    [
        (RegisterRequest, 11, "string_too_short"),
        (RegisterRequest, 129, "string_too_long"),
        (LoginRequest, 0, "string_too_short"),
        (LoginRequest, 129, "string_too_long"),
    ],
)
def test_password_lengths_outside_the_limits_are_rejected(
    model: type[BaseModel], length: int, error: str
) -> None:
    assert _error_types(model, {"email": EMAIL, "password": _password(length)}) == [
        ("password", error)
    ]


@pytest.mark.parametrize(
    ("model", "length"),
    [(RegisterRequest, 12), (RegisterRequest, 128), (LoginRequest, 1), (LoginRequest, 128)],
)
def test_password_lengths_at_the_limits_are_accepted(model: type[BaseModel], length: int) -> None:
    model.model_validate({"email": EMAIL, "password": _password(length)})


def test_password_length_counts_code_points_not_bytes() -> None:
    emoji = "\U0001f510"  # one code point, four UTF-8 bytes

    _register(password=emoji * 12)
    _register(password=emoji * 128)
    assert _error_types(RegisterRequest, {"email": EMAIL, "password": emoji * 11}) == [
        ("password", "string_too_short")
    ]


def test_a_password_is_never_trimmed_and_has_no_composition_rules() -> None:
    padded = "  " + _password(12) + "  "
    lower_only = "abcdefghijkl"
    spaces_only = " " * 12

    for password in (padded, lower_only, spaces_only):
        assert _register(password=password).password.get_secret_value() == password


def test_a_password_is_masked_everywhere_but_get_secret_value() -> None:
    password = _password(24)
    request = _register(password=password)

    for rendered in (repr(request), str(request), request.model_dump_json(), str(request.password)):
        assert password not in rendered
    assert request.model_dump()["password"] == SecretStr(password)


# ------------------------------------------------------------ email (C1)


@pytest.mark.parametrize(
    "submitted",
    [
        "   Reader@Example.ORG   ",
        "   Reader@Example.ORG",
        "Reader@Example.ORG   ",
        "\t\n Reader@Example.ORG \r\n",
        "  Reader@Example.ORG　 ",
    ],
    ids=["both-sides", "leading", "trailing", "ascii-whitespace", "unicode-whitespace"],
)
def test_surrounding_whitespace_is_trimmed_and_only_the_trimmed_value_is_kept(
    submitted: str,
) -> None:
    for request in (_register(email=submitted), _login(email=submitted)):
        assert request.email == "Reader@Example.ORG"
        assert submitted not in request.model_dump_json()


@pytest.mark.parametrize(
    "email",
    ["Reader@Example.ORG", "READER@EXAMPLE.ORG", "reader@example.org", "MiXeD.Case@Sub.Example.In"],
)
def test_casing_is_kept_exactly_as_submitted(email: str) -> None:
    assert _register(email=email).email == email
    assert _login(email=email).email == email


def test_unicode_is_never_normalised() -> None:
    composed = "Renée@example.org"  # é as one code point
    decomposed = "Renée@example.org"  # e + combining acute
    fullwidth = "Ｒeader@example.org"  # NFKC would turn this into "Reader"

    for email in (composed, decomposed, fullwidth):
        assert _register(email=email).email == email
    assert unicodedata.normalize("NFC", decomposed) == composed  # they are distinct inputs


@pytest.mark.parametrize(
    "email",
    ["a@b.c", "reader@example.org", "first.last+tag@mail.example.co.in", "ñandú@correo.es"],
)
def test_ordinary_emails_are_accepted(email: str) -> None:
    assert _register(email=email).email == email


def test_the_dot_rule_is_read_literally() -> None:
    """S5-D5 (approved): the domain needs a dot that is neither its first nor last character."""
    assert _register(email="a@.example.org").email == "a@.example.org"
    assert _register(email="a@example.org.").email == "a@example.org."


@pytest.mark.parametrize(
    "email",
    [
        "Reader @Example.ORG",
        "Reader@Example .ORG",
        "Rea\tder@example.org",
        "Rea der@example.org",
        "reader.example.org",
        "a@b@example.org",
        "@example.org",
        "a" * 65 + "@example.org",
        "abc@",
        "a@localhost",
        "a@.com",
        "a@com.",
        "a@.",
        "rea\x00der@example.org",
        "rea\x1bder@example.org",
        "rea\x7fder@example.org",
        "rea\x9fder@example.org",
        "rea\ud800der@example.org",
    ],
    ids=[
        "inner-space",
        "space-in-domain",
        "inner-tab",
        "inner-nbsp",
        "no-at",
        "two-ats",
        "empty-local-part",
        "local-part-65",
        "empty-domain",
        "domain-without-dot",
        "dot-first",
        "dot-last",
        "dot-only",
        "nul",
        "escape",
        "delete",
        "c1-control",
        "lone-surrogate",
    ],
)
def test_structurally_invalid_emails_are_rejected(email: str) -> None:
    assert _email_error(email) == [("email", "value_error")]


def test_the_local_part_may_be_64_characters() -> None:
    email = "a" * 64 + "@example.org"

    assert _register(email=email).email == email


def test_the_whole_email_is_3_to_254_characters_after_trimming() -> None:
    """At most 254 in all: 1 + "@" + 253 is 255, so the total bounds the domain first."""
    longest = "a@" + "b" * 248 + ".org"  # 254 characters; a 252-character domain
    assert _register(email=f"  {longest}  ").email == longest
    assert _email_error("a@" + "b" * 249 + ".org") == [("email", "string_too_long")]
    assert _email_error("   a@   ") == [("email", "string_too_short")]


@pytest.mark.parametrize("email", [123, None, ["a@b.c"], {"email": "a@b.c"}, True])
def test_a_non_string_email_is_rejected(email: object) -> None:
    assert _email_error(email) == [("email", "string_type")]


# ------------------------------------------------------------- display name


@pytest.mark.parametrize(
    ("submitted", "stored"),
    [
        ("Asha", "Asha"),
        ("  Asha K  ", "Asha K"),
        ("ASHA", "ASHA"),
        ("Renée", "Renée"),
        ("x" * 64, "x" * 64),
        (None, None),
    ],
    ids=["plain", "trimmed", "casing-kept", "not-normalised", "64-characters", "null"],
)
def test_display_names_are_trimmed_and_otherwise_kept(
    submitted: str | None, stored: str | None
) -> None:
    assert _register(display_name=submitted).display_name == stored


def test_the_display_name_is_optional() -> None:
    assert (
        RegisterRequest.model_validate({"email": EMAIL, "password": _password(12)}).display_name
        is None
    )


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("", "string_too_short"),
        ("   ", "string_too_short"),
        ("x" * 65, "string_too_long"),
        ("Asha\nK", "value_error"),
        ("Asha\x00", "value_error"),
        ("Asha\ud800", "value_error"),
        (5, "string_type"),
    ],
    ids=["empty", "blank", "65-characters", "newline", "nul", "lone-surrogate", "not-a-string"],
)
def test_invalid_display_names_are_rejected(name: object, error: str) -> None:
    data = {"email": EMAIL, "password": _password(12), "display_name": name}

    assert _error_types(RegisterRequest, data) == [("display_name", error)]


# ----------------------------------------------------- types and missing fields


@pytest.mark.parametrize("model", [RegisterRequest, LoginRequest])
def test_missing_fields_are_required(model: type[BaseModel]) -> None:
    assert _error_types(model, {}) == [("email", "missing"), ("password", "missing")]


@pytest.mark.parametrize("password", [123, None, ["x" * 12], True])
def test_a_non_string_password_is_rejected(password: object) -> None:
    assert _error_types(RegisterRequest, {"email": EMAIL, "password": password}) == [
        ("password", "string_type")
    ]


def test_a_lone_surrogate_password_is_rejected_for_both_endpoints() -> None:
    password = _password(12) + "\ud800"

    for model in (RegisterRequest, LoginRequest):
        assert _error_types(model, {"email": EMAIL, "password": password}) == [
            ("password", "value_error")
        ]


def test_validation_errors_never_carry_the_submitted_values() -> None:
    password = _password(8)  # too short for registration
    with pytest.raises(ValidationError) as caught:
        RegisterRequest.model_validate(
            {"email": "not-an-email-" + password, "password": password, "surplus": password}
        )

    assert password not in str(caught.value)
    assert password not in repr(caught.value)


# --------------------------------------------------------------- UserProfile

_CREATED = datetime(2026, 9, 30, 9, 35, 6, 987_654, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def _profile(**fields: Any) -> UserProfile:
    values: dict[str, Any] = {
        "id": uuid.UUID("0f8fad5b-d9cb-469f-a165-70867728950e"),
        "email": EMAIL,
        "display_name": None,
        "timezone_offset_minutes": 0,
        "created_at": _CREATED,
    }
    return UserProfile.model_validate({**values, **fields})


def test_the_profile_serialises_to_exactly_the_contract() -> None:
    assert _profile().model_dump(mode="json") == {
        "id": "0f8fad5b-d9cb-469f-a165-70867728950e",
        "email": EMAIL,
        "display_name": None,
        "timezone_offset_minutes": 0,
        "created_at": "2026-09-30T04:05:06Z",  # UTC, whole seconds (C9)
    }


def test_the_profile_needs_a_time_zone_aware_created_at() -> None:
    with pytest.raises(ValidationError) as caught:
        _profile(created_at=datetime(2026, 9, 30, 4, 5, 6))  # deliberately naive

    assert [error["type"] for error in caught.value.errors()] == ["timezone_aware"]


@pytest.mark.parametrize("field", ["password", "password_hash", "access_token", "status", "jti"])
def test_the_profile_has_no_internal_field(field: str) -> None:
    assert set(UserProfile.model_fields) == {
        "id",
        "email",
        "display_name",
        "timezone_offset_minutes",
        "created_at",
    }
    with pytest.raises(ValidationError):
        _profile(**{field: "x"})


# ----------------------------------------------------------------- TokenPair


def _tokens(**fields: Any) -> TokenPair:
    values: dict[str, Any] = {
        "access_token": "access." + secrets.token_hex(8),
        "expires_in": 900,
        "refresh_token": "refresh." + secrets.token_hex(8),
        "refresh_expires_in": 2_592_000,
    }
    return TokenPair.model_validate({**values, **fields})


def test_the_token_pair_serialises_to_exactly_the_contract() -> None:
    pair = _tokens()

    assert pair.model_dump(mode="json") == {
        "token_type": "Bearer",
        "access_token": pair.access_token,
        "expires_in": 900,
        "refresh_token": pair.refresh_token,
        "refresh_expires_in": 2_592_000,
    }


def test_the_token_pair_keeps_its_tokens_out_of_its_repr() -> None:
    pair = _tokens()

    assert pair.access_token not in repr(pair)
    assert pair.refresh_token not in repr(pair)


@pytest.mark.parametrize(
    "fields",
    [{"token_type": "bearer"}, {"token_type": "MAC"}, {"expires_in": "soon"}, {"scope": "all"}],
    ids=["lower-case-type", "other-type", "non-integer-lifetime", "extra-field"],
)
def test_the_token_pair_rejects_anything_off_contract(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _tokens(**fields)
