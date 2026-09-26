"""ConstitutionX API entrypoint — §7.2.

Mounts configuration, structured logging, request correlation, the security
headers, CORS, the error taxonomy and the health probes. The module registry in
§4 and the endpoint registry in §9.7 bound what may ever be added here.

Served as a factory so importing this module has no side effect and a missing
variable fails at start, not at import time::

    uvicorn app.main:create_app --factory
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.v1.health.routes import router as health_router
from app.core.config import Settings, get_settings
from app.core.errors import ErrorBoundaryMiddleware, register_exception_handlers
from app.core.logging import configure_logging
from app.core.request_context import RequestContextMiddleware
from app.core.security import SecurityHeadersMiddleware, add_cors

API_TITLE = "ConstitutionX API"
API_VERSION = "0.1.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI application.

    Settings are injectable so tests can construct an app without a process-wide
    environment, and so a missing variable fails at startup (REQ-ENV-004).
    """
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        # Interactive docs are a development affordance only (REQ-ENV-003).
        docs_url=None if resolved.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if resolved.is_production else "/openapi.json",
    )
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
    return app
