"""Token and identifier-hash settings — ADR 0011, spec v3.2 (section 39).

REQ-SEC-003 (token lifetimes), REQ-SEC-015..017 (secrets), REQ-ENV-004 (fail
fast by name), REQ-OBS-003 (values never shown). Split from test_config.py to
keep each module within the REQ-ARCH-003 size limit. Every secret here is
synthetic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import (
    ConfigurationError,
    DatabaseSettings,
    Environment,
    LogLevel,
    Settings,
    get_settings,
)
from tests.conftest import AUTH_TEST_SETTINGS, NO_ENV_FILE, PLACEHOLDER_DSN, PLACEHOLDER_REDIS_URL

_DSN = PLACEHOLDER_DSN
_BASE: dict[str, Any] = {
    "app_env": Environment.DEVELOPMENT,
    "log_level": LogLevel.INFO,
    "api_base_path": "/api/v1",
    "database_url": _DSN,
    "db_pool_size": 1,
    "db_max_overflow": 0,
    "redis_url": PLACEHOLDER_REDIS_URL,
    **AUTH_TEST_SETTINGS,
    **NO_ENV_FILE,
}


def _settings_with(**overrides: Any) -> Settings:
    kwargs: dict[str, Any] = {**_BASE, **overrides}
    return Settings(**kwargs)


def _locs(excinfo: pytest.ExceptionInfo[ValidationError]) -> list[str]:
    return [".".join(map(str, err["loc"])) for err in excinfo.value.errors()]


def _synthetic_secret(n_bytes: int, char: str = "k") -> str:
    """A made-up secret of exactly ``n_bytes`` UTF-8 bytes."""
    return char * (n_bytes // len(char.encode()))


@pytest.mark.parametrize("seconds", [60, 900])
def test_access_lifetime_accepts_60_to_900_seconds(seconds: int) -> None:
    assert _settings_with(jwt_access_ttl_seconds=seconds).jwt_access_ttl_seconds == seconds


@pytest.mark.parametrize("seconds", [59, 901, 0, -1])
def test_access_lifetime_rejects_outside_60_to_900_seconds(seconds: int) -> None:
    """REQ-SEC-003: an access token lives at most 15 minutes."""
    with pytest.raises(ValidationError) as excinfo:
        _settings_with(jwt_access_ttl_seconds=seconds)

    assert _locs(excinfo) == ["jwt_access_ttl_seconds"]


@pytest.mark.parametrize("seconds", [901, 2_592_000])
def test_refresh_lifetime_accepts_longer_than_access_up_to_30_days(seconds: int) -> None:
    settings = _settings_with(jwt_access_ttl_seconds=900, jwt_refresh_ttl_seconds=seconds)

    assert settings.jwt_refresh_ttl_seconds == seconds


def test_refresh_lifetime_rejects_more_than_30_days() -> None:
    """REQ-SEC-003: a refresh token lives at most 30 days."""
    with pytest.raises(ValidationError) as excinfo:
        _settings_with(jwt_refresh_ttl_seconds=2_592_001)

    assert _locs(excinfo) == ["jwt_refresh_ttl_seconds"]


@pytest.mark.parametrize("seconds", [900, 600])
def test_refresh_lifetime_must_outlive_access(seconds: int) -> None:
    with pytest.raises(ValidationError) as excinfo:
        _settings_with(jwt_access_ttl_seconds=900, jwt_refresh_ttl_seconds=seconds)

    messages = str([err["msg"] for err in excinfo.value.errors()])
    assert "JWT_REFRESH_TTL_SECONDS" in messages
    assert "JWT_ACCESS_TTL_SECONDS" in messages


@pytest.mark.parametrize("field", ["jwt_secret", "identifier_hash_secret"])
@pytest.mark.parametrize(("n_bytes", "char"), [(32, "k"), (32, "é"), (64, "k")])
def test_secrets_of_32_bytes_or_more_are_accepted(field: str, n_bytes: int, char: str) -> None:
    value = _synthetic_secret(n_bytes, char)

    assert getattr(_settings_with(**{field: value}), field).get_secret_value() == value


@pytest.mark.parametrize("field", ["jwt_secret", "identifier_hash_secret"])
@pytest.mark.parametrize(("n_bytes", "char"), [(31, "k"), (30, "é"), (0, "k")])
def test_secrets_under_32_bytes_are_rejected_without_echo(
    field: str, n_bytes: int, char: str
) -> None:
    """Counted in UTF-8 bytes: 15 two-byte characters are 30 bytes, not 15."""
    value = _synthetic_secret(n_bytes, char)

    with pytest.raises(ValidationError) as excinfo:
        _settings_with(**{field: value})

    assert _locs(excinfo) == [field]
    if value:
        assert value not in str(excinfo.value)
        assert value not in str([err["msg"] for err in excinfo.value.errors()])


def test_the_two_secrets_must_differ() -> None:
    shared = _synthetic_secret(40, "s")

    with pytest.raises(ValidationError) as excinfo:
        _settings_with(jwt_secret=shared, identifier_hash_secret=shared)

    messages = str([err["msg"] for err in excinfo.value.errors()])
    assert "IDENTIFIER_HASH_SECRET" in messages
    assert "JWT_SECRET" in messages
    assert shared not in str(excinfo.value)


def test_the_token_secrets_are_never_shown() -> None:
    """SecretStr: repr, str, dumps and JSON all mask both secrets."""
    jwt, identifier = _synthetic_secret(40, "j"), _synthetic_secret(40, "i")
    settings = _settings_with(jwt_secret=jwt, identifier_hash_secret=identifier)

    rendered = (
        repr(settings),
        str(settings),
        str(settings.model_dump()),
        settings.model_dump_json(),
    )
    for text in rendered:
        assert jwt not in text
        assert identifier not in text


def test_a_rejected_value_never_reaches_the_error_text() -> None:
    """hide_input_in_errors: a failing field's input stays out of str(ValidationError)."""
    password = "".join(["synthetic", "-", "db", "-", "pw"])

    database_only: dict[str, Any] = {
        "database_url": f"postgresql://u:{password}@db/cx",
        "_env_file": None,
    }

    with pytest.raises(ValidationError) as settings_error:
        _settings_with(database_url=f"postgresql://u:{password}@db/cx")
    with pytest.raises(ValidationError) as database_error:
        DatabaseSettings(**database_only)

    assert password not in str(settings_error.value)
    assert password not in str(database_error.value)


def test_startup_failure_names_the_secret_but_never_its_value(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The loader's message and its chained cause both omit the value (REQ-ENV-004)."""
    short = _synthetic_secret(12, "t")
    for name, value in {
        "APP_ENV": "development",
        "LOG_LEVEL": "INFO",
        "API_BASE_PATH": "/api/v1",
        "DATABASE_URL": _DSN,
        "DB_POOL_SIZE": "1",
        "DB_MAX_OVERFLOW": "0",
        "REDIS_URL": "redis://127.0.0.1:9/0",
        "JWT_SECRET": short,
        "JWT_ACCESS_TTL_SECONDS": "900",
        "JWT_REFRESH_TTL_SECONDS": "2592000",
        "IDENTIFIER_HASH_SECRET": _synthetic_secret(40, "i"),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)  # no .env
    get_settings.cache_clear()
    try:
        with pytest.raises(ConfigurationError) as excinfo:
            get_settings()
    finally:
        get_settings.cache_clear()

    assert "JWT_SECRET" in str(excinfo.value)
    assert short not in str(excinfo.value)
    assert short not in str(excinfo.value.__cause__)


def test_secret_fields_are_secret_strings() -> None:
    settings = _settings_with()

    assert isinstance(settings.jwt_secret, SecretStr)
    assert isinstance(settings.identifier_hash_secret, SecretStr)
