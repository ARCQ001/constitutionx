"""Error taxonomy, message catalog and global error handling.

§9.3 (REQ-API-004) fixes the HTTP status for each code prefix, §34 (REQ-ERR-001)
fixes the user-facing message, and §9.2 (REQ-API-002) fixes the error envelope.
This module is the backend half of the "one catalog" §34 names; the mobile half
is `mobile/lib/core/errors/`.

Every error leaves the API as `{"error": {code, message, request_id, details}}`.
The message is always the catalog message — never an exception's text — so
nothing internal can reach a client (REQ-API-003, REQ-ERR-002).

Codes with no status yet (the REQ-API-005 AI and media codes) are *reserved*:
they exist so later phases share one vocabulary, but §9.3 gives them no HTTP
status and §34 gives two of them no message. They cannot be raised until the
phase that first needs each one makes that normative addition.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.request_context import get_request_id, record_error_code
from app.schemas.envelope import ErrorBody, ErrorDetail, ErrorEnvelope

_log = logging.getLogger("app.errors")


class ErrorCode(StrEnum):
    """Every error code the backend may emit or has reserved."""

    # Raisable — HTTP status from the §9.3 prefix table.
    VALIDATION_FAILED = "VALIDATION_FAILED"
    AUTH_SESSION_EXPIRED = "AUTH_SESSION_EXPIRED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    CONFLICT_INVALID_TRANSITION = "CONFLICT_INVALID_TRANSITION"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    # Raisable, but outside §9.3: the table has no row for HTTP 405. Recorded
    # as a contract gap for a later controlled specification update.
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    # Reserved — REQ-API-005. No §9.3 status yet; not raisable in Phase 2.
    AI_INSUFFICIENT_EVIDENCE = "AI_INSUFFICIENT_EVIDENCE"
    AI_CITATION_VALIDATION_FAILED = "AI_CITATION_VALIDATION_FAILED"
    AI_UPSTREAM_TIMEOUT = "AI_UPSTREAM_TIMEOUT"
    AI_UNSAFE_REQUEST = "AI_UNSAFE_REQUEST"
    MEDIA_NOT_READY = "MEDIA_NOT_READY"
    MEDIA_URL_EXPIRED = "MEDIA_URL_EXPIRED"


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    """HTTP status and user-safe message for one code. ``None`` = not yet set."""

    status: int | None
    message: str | None


# §34 messages are copied verbatim. VALIDATION_FAILED, RESOURCE_NOT_FOUND and
# METHOD_NOT_ALLOWED are not in §34; their wording was approved for Phase 2.
# OFFLINE is in §34 but is produced only by the client, so it is not here.
CATALOG: dict[ErrorCode, ErrorSpec] = {
    ErrorCode.VALIDATION_FAILED: ErrorSpec(400, "Some of the information sent isn't valid."),
    ErrorCode.AUTH_SESSION_EXPIRED: ErrorSpec(401, "Your session expired. Please sign in again."),
    ErrorCode.RESOURCE_NOT_FOUND: ErrorSpec(404, "We couldn't find what you were looking for."),
    ErrorCode.METHOD_NOT_ALLOWED: ErrorSpec(405, "That action isn't supported here."),
    ErrorCode.CONFLICT_INVALID_TRANSITION: ErrorSpec(
        409, "That option isn't available at this step."
    ),
    ErrorCode.RATE_LIMITED: ErrorSpec(
        429, "You've made a lot of requests. Please wait a moment and try again."
    ),
    ErrorCode.INTERNAL_ERROR: ErrorSpec(500, "Something went wrong on our side. Please try again."),
    ErrorCode.UPSTREAM_UNAVAILABLE: ErrorSpec(
        503, "The learning service is temporarily unavailable. Please try again shortly."
    ),
    ErrorCode.AI_INSUFFICIENT_EVIDENCE: ErrorSpec(
        None, "I couldn't find enough source material to answer that reliably."
    ),
    ErrorCode.AI_CITATION_VALIDATION_FAILED: ErrorSpec(
        None, "I couldn't verify sources for that answer, so I'm not showing it."
    ),
    ErrorCode.AI_UPSTREAM_TIMEOUT: ErrorSpec(None, None),
    ErrorCode.AI_UNSAFE_REQUEST: ErrorSpec(None, None),
    ErrorCode.MEDIA_NOT_READY: ErrorSpec(
        None, "This video isn't available yet. Please check back soon."
    ),
    ErrorCode.MEDIA_URL_EXPIRED: ErrorSpec(None, "Playback link expired. Tap play again."),
}


def is_reserved(code: ErrorCode) -> bool:
    """True if the code has no HTTP status or message yet and cannot be raised."""
    spec = CATALOG[code]
    return spec.status is None or spec.message is None


class AppError(Exception):
    """An error with a catalog code. The only exception application code raises.

    The exception carries no free text: what a client sees comes from the
    catalog, and field-level ``details`` are structured.
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        details: list[ErrorDetail] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        if is_reserved(code):
            raise ValueError(f"{code} is reserved and cannot be raised yet")
        super().__init__(code.value)
        self.code = code
        self.details = details or []
        self.headers = headers or {}


def error_response(
    code: ErrorCode,
    *,
    details: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build the §9.2 error envelope for ``code``, tagged with the request id."""
    spec = CATALOG[code]
    if spec.status is None or spec.message is None:
        raise ValueError(f"{code} is reserved and cannot be returned yet")
    record_error_code(code.value)
    body = ErrorEnvelope(
        error=ErrorBody(
            code=code.value,
            message=spec.message,
            request_id=get_request_id(),
            details=details or [],
        )
    )
    return JSONResponse(body.model_dump(), status_code=spec.status, headers=headers)


# ---------------------------------------------------------------- validation

_LOCATIONS = {"query", "path", "header", "cookie", "body"}


def _field(error: dict[str, Any]) -> str:
    """``("query", "page_size")`` → ``"page_size"``; nested body fields keep dots."""
    loc = tuple(error.get("loc", ()))
    if not loc:
        return "request"
    if error.get("type") == "json_invalid":
        return "body"  # the location holds a character offset, not a field
    parts = loc[1:] if loc[0] in _LOCATIONS else loc
    return ".".join(str(part) for part in parts) or str(loc[0])


def _issue(error: dict[str, Any]) -> str:
    """A short, safe description of what is wrong with a field.

    Built from the error type and the schema's own limits only. The submitted
    value (``input``) is never included — it is untrusted and may be sensitive.
    """
    ctx = error.get("ctx") or {}
    kind = error.get("type", "")
    phrases = {
        "missing": "is required",
        "less_than_equal": f"must be ≤ {ctx.get('le')}",
        "greater_than_equal": f"must be ≥ {ctx.get('ge')}",
        "less_than": f"must be < {ctx.get('lt')}",
        "greater_than": f"must be > {ctx.get('gt')}",
        "int_parsing": "must be a whole number",
        "int_type": "must be a whole number",
        "string_too_long": f"must be at most {ctx.get('max_length')} characters",
        "string_too_short": f"must be at least {ctx.get('min_length')} characters",
        "json_invalid": "is not valid JSON",
    }
    return phrases.get(kind, "is not valid")


def validation_details(exc: RequestValidationError) -> list[ErrorDetail]:
    return [ErrorDetail(field=_field(e), issue=_issue(e)) for e in exc.errors()]


# ------------------------------------------------------------------ handlers


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(exc.code, details=exc.details, headers=exc.headers)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return error_response(ErrorCode.VALIDATION_FAILED, details=validation_details(exc))


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    """Map the framework's own HTTP errors onto the taxonomy.

    Routing produces 404 and 405; FastAPI produces 400 for a body it cannot
    parse. Application code raises AppError, never HTTPException, so any other
    status here is a defect and is reported as an internal error rather than
    passed through with a code the catalog lacks.
    """
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 400:
        return error_response(ErrorCode.VALIDATION_FAILED)
    if exc.status_code == 404:
        return error_response(ErrorCode.RESOURCE_NOT_FOUND)
    if exc.status_code == 405:
        allow = (exc.headers or {}).get("Allow")
        return error_response(
            ErrorCode.METHOD_NOT_ALLOWED, headers={"Allow": allow} if allow else None
        )
    _log.error("unmapped_http_exception", extra={"status_code": exc.status_code})
    return error_response(ErrorCode.INTERNAL_ERROR)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)


# ------------------------------------------------------------ error boundary


class ErrorBoundaryMiddleware:
    """Turns any unhandled exception into the §9.2 ``INTERNAL_ERROR`` envelope.

    FastAPI's handler for plain ``Exception`` runs in Starlette's outermost
    middleware, after every other middleware has unwound — too late for the
    request id, which is why Phase 1's 500s carried none. This boundary sits
    inside the request-context scope, so the id, the security headers and the
    access log all apply to a 500 exactly as to any other response.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            # The traceback goes to the server log — redacted — and never to
            # the client (REQ-API-003, §36.2 "no stack trace in 500").
            _log.exception("unhandled_exception", extra={"error_code": "INTERNAL_ERROR"})
            if started:
                raise
            response = error_response(ErrorCode.INTERNAL_ERROR)
            await response(scope, receive, send)
