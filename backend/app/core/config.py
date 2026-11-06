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

    # --- Phase 11/12: Gemini (backend only, REQ-FE-008; ADR 0016) --------
    # Keys are SecretStr: never printed, logged or echoed in a validation error.
    gemini_api_key: SecretStr | None = None
    #: Grounded generation (answers, summaries, scenario explanations).
    #: Release candidate (owner approval 2026-10-19); limited 10-case evaluation in
    #: tests/eval/model-eval-2026-10-19.json. Configurable; no automatic fallback.
    gemini_model: str = "gemini-3.5-flash-lite"
    #: Short structured stages: follow-up condensing, language, scenario fact extraction.
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_temperature: float = Field(default=0.2, ge=0.0, le=0.3)  # REQ-GEN-005
    gemini_max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    gemini_timeout_seconds: int = Field(default=20, ge=1, le=30)  # REQ-GEN-005: ≤ 30 s
    #: Gemini 3 thinking level for generation (fast stages always use the lowest).
    gemini_thinking_level: str = Field(default="low", pattern="^(minimal|low|medium|high)$")

    # --- Phase 11: embeddings and the vector store (REQ-RAG-006; ADR 0017) ---
    embedding_model: str = "gemini-embedding-2"
    embedding_dim: int = Field(default=768, ge=128, le=3072)  # REQ-RAG-002
    #: Chroma (owner technology decision, ADR 0017). "local": a Chroma server on this machine
    #: (`chroma run`), no account. "cloud": Chroma Cloud with the three CHROMA_* values below.
    chroma_mode: str = Field(default="local", pattern="^(local|cloud)$")
    chroma_host: str = "127.0.0.1"
    chroma_port: int = Field(default=8001, ge=1, le=65535)
    chroma_api_key: SecretStr | None = None
    chroma_tenant: str | None = None
    chroma_database: str | None = None
    #: Collection name prefixes; the embedding model and dimension are appended, so vectors
    #: from different models can never share a collection (REQ-RAG-002).
    vector_collection: str = "constitutionx-authoritative"
    vector_user_collection: str = "constitutionx-user-documents"

    # --- AI kill switches and global ceilings (REQ-COST-003/004; ADR 0016) --
    ai_teacher_enabled: bool = False
    ai_documents_enabled: bool = False
    scenario_ai_enabled: bool = False
    # ADR 0018: Role Play written decisions (needs scenario_ai_enabled too). Off by default.
    role_play_custom_decisions_enabled: bool = False
    ai_daily_generation_ceiling: int = Field(default=500, ge=0)
    ai_daily_embedding_ceiling: int = Field(default=5000, ge=0)
    ai_daily_document_page_ceiling: int = Field(default=1000, ge=0)
    #: Provider free-tier daily limits, when known (AI Studio); the lower limit applies.
    gemini_free_daily_generation_limit: int | None = Field(default=None, ge=0)
    gemini_free_daily_embedding_limit: int | None = Field(default=None, ge=0)
    ai_graph_deadline_seconds: int = Field(default=45, ge=5, le=120)
    #: User documents (§9.6 v3.5, REQ-AIT-002).
    document_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    document_max_pages: int = Field(default=100, ge=1)
    document_max_stored: int = Field(default=20, ge=1)
    document_retention_days: int = Field(default=30, ge=1, le=365)
    #: Development only: comma-separated SHA-256 hashes of the synthetic test fixtures. When
    #: set, any other upload is refused before it is stored, so a wrongly chosen file never
    #: reaches extraction, OCR or the AI provider. A filename is never evidence of safety.
    document_test_allowlist: str | None = None

    @property
    def document_allowed_hashes(self) -> frozenset[str] | None:
        if not self.document_test_allowlist:
            return None
        hashes = self.document_test_allowlist.split(",")
        return frozenset(h.strip().lower() for h in hashes if h.strip())

    # --- Phase 8: media storage and CDN (REQ-VID-035) -------------------
    media_storage_provider: str | None = None
    media_bucket: str | None = None
    media_region: str | None = None
    media_access_key: str | None = None
    media_secret_key: str | None = None
    media_cdn_base_url: str | None = None
    media_signed_url_ttl_seconds: int | None = Field(default=None, le=900)
    #: CDN token key (Bunny token authentication); never logged, never sent to Flutter.
    media_signing_key: SecretStr | None = None
    #: ``MEDIA_STORAGE_PROVIDER=local``: a directory standing in for object storage, served by
    #: ``scripts/local_media_server.py`` standing in for the CDN. Development only.
    media_local_root: str | None = None
    #: Development only: serve videos whose topic is ``synthetic-fixture`` (labelled test
    #: media, never educational content) although they are not reviewed. Default off.
    media_dev_fixtures_enabled: bool = False
    #: Server-verifiable progress ordering (playback-session token + sequence). Needs
    #: migration 0012 (pending owner approval); off keeps the timestamp ordering.
    video_progress_sessions: bool = False

    # --- Phase 11/14: retrieval tuning (REQ-RAG-003) ---------------------
    retrieval_top_k: int = Field(default=8, ge=1, le=50)
    #: Provisional until tuned against the eval set (§36.4); cosine similarity.
    retrieval_min_score: float = Field(default=0.55, ge=0.0, le=1.0)
    rag_context_token_budget: int = Field(default=6000, ge=500, le=6000)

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
    def _ai_switches_need_their_keys(self) -> Self:
        """REQ-COST-004: a switched-on AI feature needs its provider key and vector store."""
        enabled = self.ai_teacher_enabled or self.ai_documents_enabled or self.scenario_ai_enabled
        if enabled and not self.gemini_api_key:
            raise ValueError("an enabled AI feature needs GEMINI_API_KEY")
        cloud = (self.chroma_api_key, self.chroma_tenant, self.chroma_database)
        if enabled and self.chroma_mode == "cloud" and not all(cloud):
            raise ValueError(
                "CHROMA_MODE=cloud needs CHROMA_API_KEY, CHROMA_TENANT and CHROMA_DATABASE"
            )
        return self

    @model_validator(mode="after")
    def _local_media_in_development_only(self) -> Self:
        """Local media storage and unreviewed synthetic fixtures never leave development."""
        local = self.media_storage_provider == "local" or self.media_dev_fixtures_enabled
        if local and self.app_env is not Environment.DEVELOPMENT:
            raise ValueError(
                "MEDIA_STORAGE_PROVIDER=local and MEDIA_DEV_FIXTURES_ENABLED are development only"
            )
        if self.document_test_allowlist and self.app_env is not Environment.DEVELOPMENT:
            raise ValueError("DOCUMENT_TEST_ALLOWLIST is development only")
        if self.media_storage_provider == "local" and not self.media_local_root:
            raise ValueError("MEDIA_STORAGE_PROVIDER=local needs MEDIA_LOCAL_ROOT")
        return self

    @model_validator(mode="after")
    def _rate_limiting_outside_development(self) -> Self:
        """ADR 0011, D3: rate limiting can be switched off in development only."""
        if not self.rate_limit_enabled and self.app_env is not Environment.DEVELOPMENT:
            raise ValueError("RATE_LIMIT_ENABLED must be true outside development")
        return self

    def collection_name(self, prefix: str) -> str:
        """``<prefix>-<model>-<dim>``: one embedding space per collection (REQ-RAG-002)."""
        return f"{prefix}-{self.embedding_model}-{self.embedding_dim}"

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
