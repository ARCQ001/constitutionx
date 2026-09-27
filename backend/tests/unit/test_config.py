"""Configuration tests — REQ-ENV-001, REQ-ENV-003, REQ-ENV-004, REQ-SEC-009, REQ-SEC-010,
REQ-PERF-004 (async driver, explicit pool)."""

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
    load_database_settings_or_exit,
    load_settings_or_exit,
)
from tests.conftest import AUTH_TEST_SETTINGS

# Never connected to; only its shape matters here.
_DSN = "postgresql+asyncpg://placeholder@127.0.0.1:9/unused"


def _base_kwargs() -> dict[str, object]:
    return {
        "app_env": Environment.DEVELOPMENT,
        "log_level": LogLevel.INFO,
        "api_base_path": "/api/v1",
        "database_url": _DSN,
        "db_pool_size": 5,
        "db_max_overflow": 0,
        "redis_url": "redis://127.0.0.1:9/0",
        **AUTH_TEST_SETTINGS,
        "_env_file": None,  # never read backend/.env (see tests/conftest.py)
    }


def test_required_variable_missing_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """REQ-ENV-004: a missing required variable aborts, it does not default."""
    required = (
        "APP_ENV",
        "LOG_LEVEL",
        "API_BASE_PATH",
        "DATABASE_URL",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "REDIS_URL",
        "JWT_SECRET",
        "JWT_ACCESS_TTL_SECONDS",
        "JWT_REFRESH_TTL_SECONDS",
        "IDENTIFIER_HASH_SECRET",
    )
    for name in required:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError) as excinfo:
        Settings(_env_file=None)  # type: ignore[call-arg]

    reported = {".".join(str(part) for part in err["loc"]) for err in excinfo.value.errors()}
    assert {name.lower() for name in required} <= reported


def test_get_settings_reports_names_not_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """REQ-OBS-003: the failure message names variables and echoes no values."""
    monkeypatch.setattr("app.core.config.Settings", _AlwaysInvalidSettings)
    get_settings.cache_clear()

    with pytest.raises(ConfigurationError) as excinfo:
        get_settings()

    message = str(excinfo.value)
    assert "APP_ENV" in message
    assert "super-secret-value" not in message
    get_settings.cache_clear()


def test_load_settings_or_exit_uses_config_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.core.config.Settings", _AlwaysInvalidSettings)
    get_settings.cache_clear()

    with pytest.raises(SystemExit) as excinfo:
        load_settings_or_exit()

    assert excinfo.value.code == 78
    get_settings.cache_clear()


@pytest.mark.parametrize("bad_path", ["api/v1", "/api/v1/", "v1"])
def test_base_path_must_be_absolute_without_trailing_slash(bad_path: str) -> None:
    """§9.1: the base path shape is fixed, not a matter of taste."""
    with pytest.raises(ValidationError):
        Settings(**{**_base_kwargs(), "api_base_path": bad_path})  # type: ignore[arg-type]


def test_root_base_path_is_allowed() -> None:
    assert Settings(**{**_base_kwargs(), "api_base_path": "/"}).api_base_path == "/"  # type: ignore[arg-type]


def test_signed_url_ttl_ceiling_is_enforced() -> None:
    """REQ-VID-033: signed media URLs may never outlive 15 minutes."""
    with pytest.raises(ValidationError):
        Settings(**{**_base_kwargs(), "media_signed_url_ttl_seconds": 901})  # type: ignore[arg-type]

    ok = Settings(**{**_base_kwargs(), "media_signed_url_ttl_seconds": 900})  # type: ignore[arg-type]
    assert ok.media_signed_url_ttl_seconds == 900


def test_unwired_subsystems_stay_unset() -> None:
    """Unwired providers must not acquire defaults. JWT is wired in Phase 4
    (ADR 0011) and is now required; see the token settings tests below."""
    settings = Settings(**_base_kwargs())  # type: ignore[arg-type]
    assert settings.gemini_api_key is None
    assert settings.pinecone_api_key is None
    assert settings.media_secret_key is None


def test_is_production_flag() -> None:
    assert Settings(**{**_base_kwargs(), "app_env": Environment.PRODUCTION}).is_production  # type: ignore[arg-type]
    assert not Settings(**_base_kwargs()).is_production  # type: ignore[arg-type]


def test_cors_defaults_to_no_origins() -> None:
    """§0.4: no browser client, so nothing is allowed unless configured."""
    assert Settings(**_base_kwargs()).cors_origins == ()  # type: ignore[arg-type]
    blank = Settings(**{**_base_kwargs(), "cors_allowed_origins": " , "})  # type: ignore[arg-type]
    assert blank.cors_origins == ()


def test_cors_origins_are_parsed_from_a_comma_separated_list() -> None:
    settings = Settings(
        **{  # type: ignore[arg-type]
            **_base_kwargs(),
            "cors_allowed_origins": " https://a.example.org, https://b.example.org:8443 ",
        }
    )

    assert settings.cors_origins == ("https://a.example.org", "https://b.example.org:8443")


@pytest.mark.parametrize(
    "bad_origins",
    [
        "*",
        "https://a.example.org,*",
        "https://a.example.org/",
        "https://a.example.org/path",
        "https://a.example.org?x=1",
        "https://user:pw@a.example.org",
        "ftp://a.example.org",
        "a.example.org",
    ],
)
def test_cors_rejects_wildcards_and_non_origins(bad_origins: str) -> None:
    """REQ-SEC-010: an explicit allow-list of bare origins; ``*`` is never accepted."""
    with pytest.raises(ValidationError):
        Settings(**{**_base_kwargs(), "cors_allowed_origins": bad_origins})  # type: ignore[arg-type]


@pytest.mark.parametrize("env", [Environment.STAGING, Environment.PRODUCTION])
def test_cors_requires_https_outside_development(env: Environment) -> None:
    """REQ-SEC-009: staging and production are HTTPS only."""
    with pytest.raises(ValidationError, match="https"):
        Settings(
            **{  # type: ignore[arg-type]
                **_base_kwargs(),
                "app_env": env,
                "cors_allowed_origins": "http://a.example.org",
            }
        )

    ok = Settings(
        **{  # type: ignore[arg-type]
            **_base_kwargs(),
            "app_env": env,
            "cors_allowed_origins": "https://a.example.org",
        }
    )
    assert ok.cors_origins == ("https://a.example.org",)


def test_cors_allows_http_origins_in_development() -> None:
    settings = Settings(
        **{**_base_kwargs(), "cors_allowed_origins": "http://localhost:3000"}  # type: ignore[arg-type]
    )

    assert settings.cors_origins == ("http://localhost:3000",)


@pytest.mark.parametrize(
    "scheme",
    ["postgresql://", "postgres://", "postgresql+psycopg://", "sqlite+aiosqlite://"],
)
def test_database_url_must_use_the_asyncpg_driver(scheme: str) -> None:
    """P3-D1 / REQ-PERF-004: only the async asyncpg driver is accepted."""
    secret = "".join(["pw", "-", "not", "-", "echoed"])
    with pytest.raises(ValidationError) as excinfo:
        Settings(**{**_base_kwargs(), "database_url": f"{scheme}u:{secret}@db/cx"})  # type: ignore[arg-type]

    # The failure names the field and never repeats the value (REQ-OBS-003).
    rendered = str([err["msg"] for err in excinfo.value.errors()])
    assert "postgresql+asyncpg" in rendered
    assert secret not in rendered


def test_database_failure_message_names_the_variable_not_its_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "".join(["pw", "-", "not", "-", "echoed"])
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("API_BASE_PATH", "/api/v1")
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{secret}@db/cx")
    monkeypatch.setenv("DB_POOL_SIZE", "5")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "0")
    get_settings.cache_clear()
    try:
        with pytest.raises(ConfigurationError) as excinfo:
            get_settings()
    finally:
        get_settings.cache_clear()

    assert "DATABASE_URL" in str(excinfo.value)
    assert secret not in str(excinfo.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [("db_pool_size", 0), ("db_pool_size", -1), ("db_max_overflow", -1)],
)
def test_pool_sizes_are_bounded(field: str, value: int) -> None:
    """REQ-PERF-004: the pool is configured explicitly, and sensibly."""
    with pytest.raises(ValidationError):
        Settings(**{**_base_kwargs(), field: value})  # type: ignore[arg-type]


def test_pool_settings_are_read() -> None:
    settings = Settings(**{**_base_kwargs(), "db_pool_size": 7, "db_max_overflow": 3})  # type: ignore[arg-type]

    assert (settings.db_pool_size, settings.db_max_overflow) == (7, 3)


# ------------------------------------------------------------ Redis (ADR 0011)


def _settings_with(**overrides: Any) -> Settings:
    """``Settings`` from the base values; the typed mapping needs no suppression."""
    kwargs: dict[str, Any] = {**_base_kwargs(), **overrides}
    return Settings(**kwargs)


def _redis_url_with_secret(scheme: str) -> tuple[str, str]:
    secret = "".join(["redis", "-", "pw", "-", "not", "-", "echoed"])
    return f"{scheme}:{secret}@127.0.0.1:6379/0", secret


@pytest.mark.parametrize("scheme", ["redis://", "rediss://"])
def test_redis_url_accepts_redis_and_tls(scheme: str) -> None:
    url, _ = _redis_url_with_secret(scheme)

    assert _settings_with(redis_url=url).redis_url.get_secret_value() == url


@pytest.mark.parametrize(
    "scheme", ["http://", "unix://", "postgresql+asyncpg://", "redis+sentinel://", ""]
)
def test_redis_url_rejects_other_schemes_without_echo(scheme: str) -> None:
    url, secret = _redis_url_with_secret(scheme)

    with pytest.raises(ValidationError) as excinfo:
        _settings_with(redis_url=url)

    # The failure names the field and never repeats the value (REQ-OBS-003).
    errors = excinfo.value.errors()
    assert [".".join(map(str, err["loc"])) for err in errors] == ["redis_url"]
    assert secret not in str([err["msg"] for err in errors])


def test_redis_url_is_never_shown() -> None:
    """A SecretStr: repr, str and serialised forms mask the password."""
    url, secret = _redis_url_with_secret("redis://")
    settings = _settings_with(redis_url=url)

    for rendered in (repr(settings), str(settings), settings.model_dump_json()):
        assert secret not in rendered


def test_a_missing_redis_url_is_reported_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """REQ-ENV-004: startup fails on the missing variable, by name."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    kwargs: dict[str, Any] = {k: v for k, v in _base_kwargs().items() if k != "redis_url"}

    with pytest.raises(ValidationError) as excinfo:
        Settings(**kwargs)

    assert [".".join(map(str, err["loc"])) for err in excinfo.value.errors()] == ["redis_url"]


# ------------------------------------------------ database-only settings (D9)

# Every variable the full Settings reads. The database-only loader must not
# need any of them except DATABASE_URL (ADR 0011, D9).
_APPLICATION_VARIABLES = tuple(name.upper() for name in Settings.model_fields)


@pytest.fixture
def only_database_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """No application variable set, and no ``.env`` in the working directory."""
    for name in _APPLICATION_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


def test_database_settings_hold_only_the_database_url() -> None:
    assert set(DatabaseSettings.model_fields) == {"database_url"}


def test_database_settings_load_with_only_database_url(
    only_database_url: pytest.MonkeyPatch,
) -> None:
    only_database_url.setenv("DATABASE_URL", _DSN)

    assert load_database_settings_or_exit().database_url == _DSN


def test_database_settings_require_database_url_by_name(
    only_database_url: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as excinfo:
        load_database_settings_or_exit()

    assert excinfo.value.code == 78
    assert "DATABASE_URL" in capsys.readouterr().err


def test_database_settings_reject_a_blocking_driver_without_echo(
    only_database_url: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "".join(["pw", "-", "not", "-", "echoed"])
    only_database_url.setenv("DATABASE_URL", f"postgresql://u:{secret}@db/cx")

    with pytest.raises(SystemExit) as excinfo:
        load_database_settings_or_exit()

    err = capsys.readouterr().err
    assert excinfo.value.code == 78
    assert "DATABASE_URL" in err
    assert secret not in err


class _AlwaysInvalidSettings(Settings):
    """Stands in for a settings load that fails on a required variable."""

    def __init__(self, **_: object) -> None:
        raise ValidationError.from_exception_data(
            "Settings",
            [
                {
                    "type": "missing",
                    "loc": ("app_env",),
                    "input": "super-secret-value",
                }
            ],
        )


# ----------------------------------- tokens and identifier hashing (ADR 0011)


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
