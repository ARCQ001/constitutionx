"""ConstitutionX API entrypoint — §7.2.

Phase 0 mounts configuration, request correlation and the health probes. The
response envelope, structured logging and the error taxonomy arrive in Phase 2
(§42); the module registry in §4 and the endpoint registry in §9.7 bound what
may ever be added here.

Served as a factory so importing this module has no side effect and a missing
variable fails at start, not at import time::

    uvicorn app.main:create_app --factory
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.v1.health.routes import router as health_router
from app.core.config import Settings, get_settings
from app.core.request_context import RequestIdMiddleware

API_TITLE = "ConstitutionX API"
API_VERSION = "0.1.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI application.

    Settings are injectable so tests can construct an app without a process-wide
    environment, and so a missing variable fails at startup (REQ-ENV-004).
    """
    resolved = settings or get_settings()

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        # Interactive docs are a development affordance only (REQ-ENV-003).
        docs_url=None if resolved.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if resolved.is_production else "/openapi.json",
    )
    app.add_middleware(RequestIdMiddleware)
    app.include_router(health_router, prefix=resolved.api_base_path)
    return app
