"""Authentication request and response models — ADR 0011 (K1 "Fields", rules C5
and C9); Stage 5 decisions S5-D4 to S5-D6 and correction C1; Stage 6 S6-D1;
Stage 8 S8-D3 and S8-D8.

Requests reject unknown fields (C5) and keep what was submitted out of error
text (``hide_input_in_errors``). Passwords and refresh tokens are
``SecretStr``: never trimmed or normalised, and masked in every repr. Lengths
count Unicode code points, and every string must be encodable as UTF-8: a lone
surrogate can be neither stored nor hashed, so it is refused here instead of
failing later (S5-D4). Length errors reuse the ``string_too_short`` /
``string_too_long`` types, so the existing handler states the limit and never
the value.

Email (C1): surrounding whitespace is trimmed with ``str.strip()`` first, the
structural rules then apply to the trimmed value, and the model keeps only that
value, its casing as submitted. Nothing else is normalised: no lower-casing,
casefolding, Unicode normalisation or domain-name conversion. Case-insensitive
equality and uniqueness are the database's (CITEXT).

Profile updates (S8-D3): only the fields actually sent are changed, so an
empty update is refused as a whole (``field: "body"``), ``display_name: null``
clears the name, and ``timezone_offset_minutes`` must be a JSON integer — a
string, float, boolean or null is refused, never coerced. Response times are
supplied by the service; no model computes one (S8-D8).
"""

from __future__ import annotations

import unicodedata
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Final, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    Strict,
    field_serializer,
    model_validator,
)
from pydantic_core import PydanticCustomError

EMAIL_MIN_LENGTH = 3
EMAIL_MAX_LENGTH = 254
LOCAL_PART_MAX_LENGTH = 64
DOMAIN_MAX_LENGTH = 253
REGISTER_PASSWORD_MIN_LENGTH = 12
LOGIN_PASSWORD_MIN_LENGTH = 1
PASSWORD_MAX_LENGTH = 128
DISPLAY_NAME_MAX_LENGTH = 64
TIMEZONE_OFFSET_MIN = -720  # ADR 0011 Fields: UTC−12:00 …
TIMEZONE_OFFSET_MAX = 840  # … to UTC+14:00, in minutes
REFRESH_TOKEN_MAX_LENGTH = 2_048  # ADR 0011 Fields; also TokenService's own bound
#: The token scheme a TokenPair names (K1); the ``Authorization`` scheme too (C10).
BEARER: Final = "Bearer"


def _check_length(value: str, minimum: int, maximum: int) -> None:
    if len(value) < minimum:
        raise PydanticCustomError("string_too_short", "too short", {"min_length": minimum})
    if len(value) > maximum:
        raise PydanticCustomError("string_too_long", "too long", {"max_length": maximum})


def _not_valid() -> PydanticCustomError:
    return PydanticCustomError("value_error", "not valid")


def _encodable(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(char) == "Cc" for char in value)


def _email(value: str) -> str:
    """Trim, then check the trimmed value; only the trimmed value remains (C1)."""
    email = value.strip()
    _check_length(email, EMAIL_MIN_LENGTH, EMAIL_MAX_LENGTH)
    local, _, domain = email.partition("@")
    if email.count("@") != 1:
        raise _not_valid()
    if not 1 <= len(local) <= LOCAL_PART_MAX_LENGTH or not 1 <= len(domain) <= DOMAIN_MAX_LENGTH:
        raise _not_valid()
    if "." not in domain[1:-1]:  # a dot that is neither first nor last (S5-D5)
        raise _not_valid()
    if any(char.isspace() for char in email) or _has_control_character(email):
        raise _not_valid()
    if not _encodable(email):
        raise _not_valid()
    return email


def _password(minimum: int) -> Callable[[SecretStr], SecretStr]:
    def check(value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()  # never trimmed or normalised
        _check_length(secret, minimum, PASSWORD_MAX_LENGTH)
        if not _encodable(secret):
            raise _not_valid()
        return value

    return check


def _display_name(value: str | None) -> str | None:
    if value is None:
        return None
    name = value.strip()
    _check_length(name, 1, DISPLAY_NAME_MAX_LENGTH)
    if _has_control_character(name) or not _encodable(name):
        raise _not_valid()
    return name


def _not_null_when_sent(value: object) -> object:
    """Optional, but a value once sent: null is reported as the type error it is."""
    if value is None:
        raise PydanticCustomError("int_type", "not a whole number")
    return value


def _refresh_token(value: SecretStr) -> SecretStr:
    """1–2,048 characters, as sent: a credential is never trimmed (S6-D1)."""
    token = value.get_secret_value()
    _check_length(token, 1, REFRESH_TOKEN_MAX_LENGTH)
    if not _encodable(token):
        raise _not_valid()
    return value


Email = Annotated[str, AfterValidator(_email)]
RegisterPassword = Annotated[SecretStr, AfterValidator(_password(REGISTER_PASSWORD_MIN_LENGTH))]
LoginPassword = Annotated[SecretStr, AfterValidator(_password(LOGIN_PASSWORD_MIN_LENGTH))]
DisplayName = Annotated[str | None, AfterValidator(_display_name)]
#: None only when not sent: a sent null is refused before the integer check.
TimezoneOffset = Annotated[
    Annotated[int, Strict(), Field(ge=TIMEZONE_OFFSET_MIN, le=TIMEZONE_OFFSET_MAX)] | None,
    BeforeValidator(_not_null_when_sent),
]
RefreshTokenText = Annotated[SecretStr, AfterValidator(_refresh_token)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class RegisterRequest(_Request):
    """``POST /auth/register``: 12–128 character password, optional display name."""

    email: Email
    password: RegisterPassword
    display_name: DisplayName = None


class LoginRequest(_Request):
    """``POST /auth/login``: 1–128 character password."""

    email: Email
    password: LoginPassword


class CancelDeletionRequest(LoginRequest):
    """``POST /auth/deletion/cancel``: the account's sign-in credentials (§47.1).

    The same fields and rules as a sign-in: a deletion request revoked every
    session, so the account proves itself again with its password."""


class RefreshRequest(_Request):
    """``POST /auth/refresh``: the refresh token of a signed-in session."""

    refresh_token: RefreshTokenText


class LogoutRequest(_Request):
    """``POST /auth/logout``: the refresh token of the session being ended (S7-D11)."""

    refresh_token: RefreshTokenText


class UpdateProfileRequest(_Request):
    """``PATCH /auth/me``: at least one field. Which fields were sent is
    ``model_fields_set``; a field left out keeps its stored value (S8-D3)."""

    display_name: DisplayName = None
    timezone_offset_minutes: TimezoneOffset = None

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise _not_valid()  # about the body as a whole: rendered as "body"
        return self


class DeleteAccountRequest(_Request):
    """``DELETE /auth/me``: the account's password, 1–128 characters as for
    login (D6). Nothing else: identity comes from the bearer token."""

    password: LoginPassword


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UserProfile(_Response):
    """The public profile (K1). No hash, status, token or other internal field."""

    id: uuid.UUID
    email: str
    display_name: str | None
    timezone_offset_minutes: int
    created_at: AwareDatetime

    @field_serializer("created_at")
    def _utc_whole_seconds(self, value: datetime) -> str:
        """UTC ISO-8601 with ``Z``, second precision (C9)."""
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class TokenPair(_Response):
    """The login response (K1). Lifetimes are whole seconds (S5-D6)."""

    token_type: Literal["Bearer"] = BEARER
    access_token: str = Field(repr=False)  # a credential: never in a repr
    expires_in: int
    refresh_token: str = Field(repr=False)
    refresh_expires_in: int


class DeletionRequested(_Response):
    """The ``DELETE /auth/me`` receipt (K1). Both times come from the service,
    which computes ``purge_after`` (D7); this model only carries them."""

    status: Literal["deletion_requested"] = "deletion_requested"
    deletion_requested_at: AwareDatetime
    purge_after: AwareDatetime

    @field_serializer("deletion_requested_at", "purge_after")
    def _utc_whole_seconds(self, value: datetime) -> str:
        """UTC ISO-8601 with ``Z``, second precision (C9)."""
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
