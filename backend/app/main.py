"""ConstitutionX API entrypoint — §7.2.

Mounts configuration, structured logging, request correlation, the security
headers, CORS, the error taxonomy, the database, Redis, the health probes, the
authentication endpoints and the content reads (Articles, Cases, Institutions,
Concepts). The module registry in §4 and the endpoint registry in §9.7 bound
what may ever be added here.

Served as a factory so importing this module has no side effect and a missing
variable fails at start, not at import time::

    uvicorn app.main:create_app --factory
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI

from app.api.v1.articles.routes import router as articles_router
from app.api.v1.auth.routes import router as auth_router
from app.api.v1.cases.routes import router as cases_router
from app.api.v1.concepts.routes import router as concepts_router
from app.api.v1.gamification.routes import router as gamification_router
from app.api.v1.health.routes import router as health_router
from app.api.v1.institutions.routes import router as institutions_router
from app.api.v1.learn.routes import router as learn_router
from app.api.v1.progress.routes import router as progress_router
from app.api.v1.quiz.routes import router as quiz_router
from app.core.config import Settings, get_settings
from app.core.denylist import AccessTokenDenylist
from app.core.errors import ErrorBoundaryMiddleware, register_exception_handlers
from app.core.identifiers import IdentifierHasher
from app.core.logging import configure_logging
from app.core.passwords import PasswordHasher
from app.core.rate_limit import RateLimiter
from app.core.readiness import ReadinessRegistry
from app.core.redis import READINESS_CHECK_NAME as CACHE_CHECK_NAME
from app.core.redis import RedisClient
from app.core.request_context import RequestContextMiddleware
from app.core.security import SecurityHeadersMiddleware, add_cors
from app.core.tokens import TokenService
from app.db.session import READINESS_CHECK_NAME as DATABASE_CHECK_NAME
from app.db.session import Database

API_TITLE = "ConstitutionX API"
API_VERSION = "0.1.0"

_log = logging.getLogger("app.main")


def _lifespan(
    database: Database, redis_client: RedisClient
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Prepare the password hasher when the application starts; release the
    Redis and database pools when it stops.

    The dummy hash is made at start-up, so the first sign-in with an unknown
    email costs one Argon2 verification like any other (Stage 5, S5-D11). The
    database is disposed even if closing Redis fails.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        passwords: PasswordHasher = app.state.password_hasher
        await passwords.verify_dummy(secrets.token_urlsafe(16))
        yield
        try:
            await redis_client.close()
        finally:
            await database.dispose()

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI application.

    Settings are injectable so tests can construct an app without a process-wide
    environment, and so a missing variable fails at startup (REQ-ENV-004).
    Building the app opens no database or Redis connection.
    """
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)
    if not resolved.rate_limit_enabled:
        # Possible in development only (ADR 0011, D3). The event alone: no
        # setting, URL, secret or environment detail goes with it.
        _log.warning("rate_limiting_disabled")

    database = Database(resolved)
    redis_client = RedisClient(resolved)
    readiness_registry = ReadinessRegistry()
    readiness_registry.register(DATABASE_CHECK_NAME, database.ping)
    readiness_registry.register(CACHE_CHECK_NAME, redis_client.ping)

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        # Interactive docs are a development affordance only (REQ-ENV-003).
        docs_url=None if resolved.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if resolved.is_production else "/openapi.json",
        lifespan=_lifespan(database, redis_client),
    )
    app.state.database = database
    app.state.redis = redis_client
    app.state.readiness_registry = readiness_registry
    # Built once per app (ADR 0011; Stage 5 S5-D1): one hashing semaphore, one
    # limiter and one access-token denylist over this app's Redis client, one
    # token service and one identifier hasher. None of them connects on creation.
    app.state.password_hasher = PasswordHasher()
    app.state.rate_limiter = RateLimiter(resolved, redis_client)
    app.state.denylist = AccessTokenDenylist(redis_client)
    app.state.token_service = TokenService(resolved)
    app.state.identifier_hasher = IdentifierHasher(resolved)
    register_exception_handlers(app)

    # The last middleware added runs first. Outermost to innermost, a request
    # passes: request context (id + access log) → security headers → CORS →
    # error boundary → FastAPI's exception handlers → the route. Every response,
    # a 500 included, therefore carries the request id and the security headers.
    app.add_middleware(ErrorBoundaryMiddleware)
    add_cors(app, resolved.cors_origins)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_router, prefix=resolved.api_base_path)
    app.include_router(auth_router, prefix=resolved.api_base_path)
    app.include_router(articles_router, prefix=resolved.api_base_path)
    app.include_router(cases_router, prefix=resolved.api_base_path)
    app.include_router(institutions_router, prefix=resolved.api_base_path)
    app.include_router(concepts_router, prefix=resolved.api_base_path)
    app.include_router(learn_router, prefix=resolved.api_base_path)
    app.include_router(progress_router, prefix=resolved.api_base_path)
    app.include_router(gamification_router, prefix=resolved.api_base_path)
    app.include_router(quiz_router, prefix=resolved.api_base_path)
    return app
