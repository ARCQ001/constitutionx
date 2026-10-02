"""Configuration tests — REQ-ENV-001, REQ-ENV-003, REQ-ENV-004, REQ-SEC-009, REQ-SEC-010,
REQ-PERF-004 (async driver, explicit pool)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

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
from app.main import create_app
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
        "RATE_LIMIT_ENABLED",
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


# ------------------------------------------------ rate limiting (ADR 0011, D3)


@pytest.mark.parametrize("env", list(Environment))
def test_rate_limiting_on_is_accepted_everywhere(env: Environment) -> None:
    assert _settings_with(app_env=env, rate_limit_enabled=True).rate_limit_enabled is True


def test_rate_limiting_may_be_off_in_development() -> None:
    assert _settings_with(rate_limit_enabled=False).rate_limit_enabled is False


@pytest.mark.parametrize("env", [Environment.STAGING, Environment.PRODUCTION])
def test_rate_limiting_must_be_on_outside_development(env: Environment) -> None:
    with pytest.raises(ValidationError) as excinfo:
        _settings_with(app_env=env, rate_limit_enabled=False)

    assert "RATE_LIMIT_ENABLED must be true outside development" in str(excinfo.value)


def _json_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


def test_disabled_rate_limiting_logs_only_the_event(capsys: pytest.CaptureFixture[str]) -> None:
    """C5: one WARNING carrying the event alone — no setting, URL or secret."""
    capsys.readouterr()
    create_app(_settings_with(rate_limit_enabled=False))
    output = capsys.readouterr().out

    lines = [line for line in _json_lines(output) if line["event"] == "rate_limiting_disabled"]
    assert len(lines) == 1
    assert lines[0]["level"] == "WARNING"
    assert set(lines[0]) == {
        "timestamp",
        "level",
        "request_id",
        "user_id_hash",
        "module",
        "event",
        "latency_ms",
        "status_code",
        "error_code",
    }
    assert [lines[0][key] for key in ("request_id", "user_id_hash", "error_code")] == [None] * 3
    secrets = [
        value.get_secret_value()
        for value in AUTH_TEST_SETTINGS.values()
        if hasattr(value, "get_secret_value")
    ]
    for forbidden in ("redis://", "postgresql", *secrets):
        assert forbidden not in output


def test_enabled_rate_limiting_logs_nothing_about_it(capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    create_app(_settings_with(rate_limit_enabled=True))

    assert "rate_limiting_disabled" not in capsys.readouterr().out
