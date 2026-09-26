"""Transport security — §32.2 (REQ-SEC-010, REQ-SEC-011).

Security headers go on every response, errors included. CORS is an explicit
allow-list read from ``CORS_ALLOWED_ORIGINS``; it is empty by default because
the product has no browser client (§0.4), and configuration rejects ``*``.
Credentials are never allowed cross-origin.

Authentication, and with it the ``Cache-Control: no-store`` obligation on
authenticated responses, arrives in Phase 4. Until then every response gets
``no-store`` unless a route sets its own caching policy.
"""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import FastAPI
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ErrorCode, error_response
from app.core.request_context import REQUEST_ID_HEADER
from app.schemas.envelope import ErrorDetail

SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("Strict-Transport-Security", "max-age=31536000"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
)

CORS_ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
CORS_ALLOWED_HEADERS = ("Authorization", "Content-Type", REQUEST_ID_HEADER)


class SecurityHeadersMiddleware:
    """Adds the REQ-SEC-011 headers; a header the route already set is kept."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS:
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)


class EnvelopeCORSMiddleware(CORSMiddleware):
    """Starlette's CORS handling, with a rejected preflight in the §9.2 envelope.

    Starlette answers a disallowed preflight with a plain-text 400. The status is
    kept; only the body becomes the error envelope, so no error leaves the API in
    another shape.
    """

    def preflight_response(self, request_headers: Headers) -> Response:
        response = super().preflight_response(request_headers)
        if response.status_code != 400:
            return response
        return error_response(
            ErrorCode.VALIDATION_FAILED,
            details=[ErrorDetail(field="origin", issue="cross-origin request not allowed")],
        )


def add_cors(app: FastAPI, origins: Sequence[str]) -> None:
    """Install CORS for exactly ``origins``. Validation lives in the settings."""
    app.add_middleware(
        EnvelopeCORSMiddleware,
        allow_origins=list(origins),
        allow_methods=list(CORS_ALLOWED_METHODS),
        allow_headers=list(CORS_ALLOWED_HEADERS),
        allow_credentials=False,
        expose_headers=[REQUEST_ID_HEADER],
    )
