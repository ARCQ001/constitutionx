"""Authentication request and response models — ADR 0011 (K1 "Fields", rules C5
and C9); Stage 5 decisions S5-D4 to S5-D6 and correction C1; Stage 6 S6-D1.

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
"""

from __future__ import annotations

import unicodedata
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_serializer,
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


class RefreshRequest(_Request):
    """``POST /auth/refresh``: the refresh token of a signed-in session."""

    refresh_token: RefreshTokenText


class LogoutRequest(_Request):
    """``POST /auth/logout``: the refresh token of the session being ended (S7-D11)."""

    refresh_token: RefreshTokenText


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
