"""Application configuration — §39 (REQ-ENV-001, REQ-ENV-002, REQ-ENV-004).

Every configuration name in §39 is declared here. Values NEVER live in source
(REQ-SEC-015); they come from the environment or a secret manager and are
rotatable without a code change (REQ-SEC-017).

Required vs optional
--------------------
A field declared without a default is required, and a missing value aborts
startup with a readable message (REQ-ENV-004). A field declared ``| None`` is
owned by a subsystem that is not wired yet; it becomes required in the phase
that activates it (§42). This keeps fail-fast honest instead of demanding
credentials for services the running process does not touch.
"""

from __future__ import annotations

import hmac
import sys
from enum import StrEnum
from functools import lru_cache
from typing import Any, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The shortest accepted JWT_SECRET and IDENTIFIER_HASH_SECRET (256 bits).
_MIN_SECRET_BYTES = 32


class Environment(StrEnum):
    """Deployment environments — §39. Separate credentials, never shared data."""

    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Settings(BaseSettings):
    """Typed configuration surface. See ``.env.example`` for the full list."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # A failed field keeps its input out of the error's text, so a rejected
        # secret or DSN cannot reach a traceback (REQ-OBS-003).
        hide_input_in_errors=True,
    )

    # --- Phase 0: active ------------------------------------------------
    app_env: Environment
    log_level: LogLevel
    api_base_path: str

    # --- Phase 3: PostgreSQL — required (ADR 0003) ---------------------
    database_url: str
    db_pool_size: int = Field(ge=1)
    db_max_overflow: int = Field(ge=0)

    # --- Phase 4: Redis — required (ADR 0011) ---------------------------
    # redis:// or rediss://. The URL carries a password, so it is a SecretStr:
    # its repr and serialised forms never show the value (REQ-OBS-003).
    redis_url: SecretStr

    # --- Phase 4: tokens and identifier hashing — required (ADR 0011) -----
    # Both secrets are SecretStr (masked in repr and serialised forms), at
    # least 32 bytes and different from each other (REQ-SEC-015..017, §39).
    jwt_secret: SecretStr
    jwt_access_ttl_seconds: int = Field(ge=60, le=900)  # REQ-SEC-003: ≤ 15 minutes
    jwt_refresh_ttl_seconds: int = Field(le=2_592_000)  # REQ-SEC-003: ≤ 30 days
    identifier_hash_secret: SecretStr  # keys the REQ-OBS-003 HMAC (spec v3.2)

    # --- Phase 11/12: Gemini (backend only, REQ-FE-008) -----------------
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    gemini_temperature: float | None = None
    gemini_max_output_tokens: int | None = None
    gemini_timeout_seconds: int | None = None

    # --- Phase 11: embeddings and Pinecone (REQ-RAG-006) ----------------
    embedding_model: str | None = None
    embedding_dim: int | None = None
    pinecone_api_key: str | None = None
    pinecone_index: str | None = None
    pinecone_namespace: str | None = None

    # --- Phase 8: media storage and CDN (REQ-VID-035) -------------------
    media_storage_provider: str | None = None
    media_bucket: str | None = None
    media_region: str | None = None
    media_access_key: str | None = None
    media_secret_key: str | None = None
    media_cdn_base_url: str | None = None
    media_signed_url_ttl_seconds: int | None = Field(default=None, le=900)

    # --- Phase 11/14: retrieval tuning ----------------------------------
    retrieval_top_k: int | None = None
    retrieval_min_score: float | None = None
    rag_context_token_budget: int | None = None

    # --- Phase 2: transport and limits ----------------------------------
    # Comma-separated browser origins, e.g. "https://app.example.org". Empty
    # means no browser origin is allowed (§0.4: there is no web client).
    cors_allowed_origins: str | None = None

    # --- Phase 4: rate limiting — required (ADR 0011, D3) ---------------
    # May be false only in development; staging and production refuse to
    # start with rate limiting switched off.
    rate_limit_enabled: bool

    @field_validator("api_base_path")
    @classmethod
    def _base_path_shape(cls, value: str) -> str:
        """§9.1 — the base path is absolute and carries no trailing slash."""
        if not value.startswith("/"):
            raise ValueError("must start with '/'")
        if len(value) > 1 and value.endswith("/"):
            raise ValueError("must not end with '/'")
        return value

    @field_validator("database_url")
    @classmethod
    def _async_postgres_driver(cls, value: str) -> str:
        return _require_asyncpg(value)

    @field_validator("redis_url")
    @classmethod
    def _redis_scheme(cls, value: SecretStr) -> SecretStr:
        """§8.2 Redis: ``redis://``, or ``rediss://`` for TLS.

        Only the scheme is checked, and the message never repeats the value:
        the URL carries a password (REQ-OBS-003).
        """
        if urlsplit(value.get_secret_value()).scheme not in {"redis", "rediss"}:
            raise ValueError("must be a redis:// or rediss:// URL")
        return value

    @field_validator("jwt_secret", "identifier_hash_secret")
    @classmethod
    def _secret_strength(cls, value: SecretStr) -> SecretStr:
        """At least 32 bytes: the HS256 key size (RFC 7518 §3.2); ADR 0011.

        Measured in UTF-8 bytes. The message never repeats the value.
        """
        if len(value.get_secret_value().encode()) < _MIN_SECRET_BYTES:
            raise ValueError(f"must be at least {_MIN_SECRET_BYTES} bytes")
        return value

    @model_validator(mode="after")
    def _refresh_outlives_access(self) -> Self:
        """ADR 0011: the refresh lifetime is longer than the access lifetime."""
        if self.jwt_refresh_ttl_seconds <= self.jwt_access_ttl_seconds:
            raise ValueError("JWT_REFRESH_TTL_SECONDS must be longer than JWT_ACCESS_TTL_SECONDS")
        return self

    @model_validator(mode="after")
    def _secrets_differ(self) -> Self:
        """ADR 0011 / §39 (v3.2): one secret must never double as the other."""
        if hmac.compare_digest(
            self.jwt_secret.get_secret_value().encode(),
            self.identifier_hash_secret.get_secret_value().encode(),
        ):
            raise ValueError("IDENTIFIER_HASH_SECRET must differ from JWT_SECRET")
        return self

    @field_validator("cors_allowed_origins")
    @classmethod
    def _cors_origin_shape(cls, value: str | None) -> str | None:
        """REQ-SEC-010 — an explicit allow-list of bare origins; never ``*``."""
        for origin in _split_origins(value):
            if origin == "*":
                raise ValueError("'*' is not allowed; list each origin explicitly")
            parts = urlsplit(origin)
            if parts.scheme not in {"http", "https"} or not parts.hostname:
                raise ValueError("each origin must be scheme://host[:port]")
            if parts.path or parts.query or parts.fragment or "@" in parts.netloc:
                raise ValueError("an origin has no path, query, fragment or credentials")
        return value

    @model_validator(mode="after")
    def _cors_https_outside_development(self) -> Self:
        """REQ-SEC-009 — staging and production accept only https origins."""
        if self.app_env is not Environment.DEVELOPMENT and any(
            not origin.startswith("https://") for origin in self.cors_origins
        ):
            raise ValueError("CORS_ALLOWED_ORIGINS must use https outside development")
        return self

    @model_validator(mode="after")
    def _rate_limiting_outside_development(self) -> Self:
        """ADR 0011, D3: rate limiting can be switched off in development only."""
        if not self.rate_limit_enabled and self.app_env is not Environment.DEVELOPMENT:
            raise ValueError("RATE_LIMIT_ENABLED must be true outside development")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def cors_origins(self) -> tuple[str, ...]:
        """The parsed CORS allow-list; empty when none is configured."""
        return _split_origins(self.cors_allowed_origins)


def _split_origins(value: str | None) -> tuple[str, ...]:
    return tuple(part.strip() for part in (value or "").split(",") if part.strip())


def _require_asyncpg(value: str) -> str:
    """REQ-PERF-004 — the async asyncpg driver (P3-D1), never a blocking one.

    Only the scheme is checked. The message never repeats the value: a DSN
    carries a password (REQ-OBS-003).
    """
    if not value.startswith("postgresql+asyncpg://"):
        raise ValueError("must be a postgresql+asyncpg:// URL")
    return value


class DatabaseSettings(BaseSettings):
    """The database connection alone — ADR 0011, D9.

    Alembic (CI stage 11) and seed validation (stage 12) need a database and
    nothing else. Loading :class:`Settings` would make them require every
    application secret, so they load only ``DATABASE_URL`` (least privilege).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,  # a rejected DSN never reaches a traceback
    )

    database_url: str

    @field_validator("database_url")
    @classmethod
    def _async_postgres_driver(cls, value: str) -> str:
        return _require_asyncpg(value)


# Settings classes read their values from the environment, not from arguments.
# Unpacking this empty mapping says so to mypy without a suppression.
_FROM_ENVIRONMENT: dict[str, Any] = {}


class ConfigurationError(RuntimeError):
    """Raised when configuration is missing or invalid — REQ-ENV-004."""


def _format_failure(error: ValidationError) -> str:
    """Render a validation failure as an operator-readable message.

    Only variable NAMES are echoed. Values are never included, so a bad secret
    cannot leak into logs or a crash report (REQ-OBS-003).
    """
    lines = ["Invalid configuration. Fix these environment variables:"]
    for item in error.errors():
        name = ".".join(str(part) for part in item["loc"]) or "<root>"
        lines.append(f"  - {name.upper()}: {item['msg']}")
    lines.append("See backend/.env.example for the full variable list.")
    return "\n".join(lines)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache settings. Aborts startup on a missing required value."""
    try:
        return Settings()  # type: ignore[call-arg]  # values come from the environment
    except ValidationError as exc:
        raise ConfigurationError(_format_failure(exc)) from exc


def load_settings_or_exit() -> Settings:
    """Entry-point helper: print the failure plainly and exit non-zero."""
    try:
        return get_settings()
    except ConfigurationError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(78) from exc  # EX_CONFIG


def load_database_settings_or_exit() -> DatabaseSettings:
    """Entry-point helper for tools that need only the database (D9).

    Fails exactly as :func:`load_settings_or_exit` does: variable names on
    stderr, never values, and exit status 78.
    """
    try:
        return DatabaseSettings(**_FROM_ENVIRONMENT)
    except ValidationError as exc:
        print(_format_failure(exc), file=sys.stderr)
        raise SystemExit(78) from exc  # EX_CONFIG
