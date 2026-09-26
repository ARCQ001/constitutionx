"""Configuration tests — REQ-ENV-001, REQ-ENV-003, REQ-ENV-004, REQ-SEC-009, REQ-SEC-010."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import (
    ConfigurationError,
    Environment,
    LogLevel,
    Settings,
    get_settings,
    load_settings_or_exit,
)


def _base_kwargs() -> dict[str, object]:
    return {
        "app_env": Environment.DEVELOPMENT,
        "log_level": LogLevel.INFO,
        "api_base_path": "/api/v1",
    }


def test_required_variable_missing_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """REQ-ENV-004: a missing required variable aborts, it does not default."""
    for name in ("APP_ENV", "LOG_LEVEL", "API_BASE_PATH"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError) as excinfo:
        Settings(_env_file=None)  # type: ignore[call-arg]

    reported = {".".join(str(part) for part in err["loc"]) for err in excinfo.value.errors()}
    assert {"app_env", "log_level", "api_base_path"} <= reported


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
    """Phase 0 wires no provider; those variables must not acquire defaults."""
    settings = Settings(**_base_kwargs())  # type: ignore[arg-type]
    assert settings.database_url is None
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
