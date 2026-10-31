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
import re
from dataclasses import dataclass
from enum import StrEnum, auto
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
    """Every error code the backend may emit or has reserved. Each value is its name."""

    @staticmethod
    def _generate_next_value_(name: str, _start: int, _count: int, _last: list[str]) -> str:
        return name  # StrEnum's default would lower-case it

    # Raisable — HTTP status from the §9.3 prefix table.
    VALIDATION_FAILED = "VALIDATION_FAILED"
    AUTH_SESSION_EXPIRED = "AUTH_SESSION_EXPIRED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    CONFLICT_INVALID_TRANSITION = "CONFLICT_INVALID_TRANSITION"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    # Raisable — authentication and accounts (Phase 4, ADR 0011 K2).
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    # auto() gives this code its own name as value, like every other code: a
    # string literal would read to the security linter as a hard-coded token.
    AUTH_TOKEN_INVALID = auto()
    FORBIDDEN_ACCOUNT_DISABLED = "FORBIDDEN_ACCOUNT_DISABLED"
    FORBIDDEN_ACCOUNT_DELETION_PENDING = "FORBIDDEN_ACCOUNT_DELETION_PENDING"
    FORBIDDEN_NOT_PERMITTED = "FORBIDDEN_NOT_PERMITTED"
    CONFLICT_EMAIL_ALREADY_REGISTERED = "CONFLICT_EMAIL_ALREADY_REGISTERED"
    # Raisable — content reads (Phase 5, §9.8 REQ-API-013, ADR 0012).
    ARTICLE_NOT_FOUND = "ARTICLE_NOT_FOUND"
    CASE_NOT_FOUND = "CASE_NOT_FOUND"
    INSTITUTION_NOT_FOUND = "INSTITUTION_NOT_FOUND"
    CONCEPT_NOT_FOUND = "CONCEPT_NOT_FOUND"
    # Raisable — progress, XP and quiz writes (REQ-API-009, REQ-QZ-005). Wording
    # decided in Phase 6 under the owner's delegated authority (2026-10-12).
    CONFLICT_IDEMPOTENCY_KEY_REUSED = "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    CONFLICT_QUIZ_CHANGED = "CONFLICT_QUIZ_CHANGED"
    # Raisable — Role Play written decisions (ADR 0018, owner-approved 2026-10-19).
    CONFLICT_ASSESSMENT_NOT_AVAILABLE = "CONFLICT_ASSESSMENT_NOT_AVAILABLE"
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
# The Phase 4 authentication codes are not in §34 either; their wording was
# approved in ADR 0011 (K2) and is copied from it verbatim. The two Phase 6
# write conflicts are not in §34; their wording was decided on 2026-10-12 under the
# owner's delegated authority.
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
    ErrorCode.AUTH_INVALID_CREDENTIALS: ErrorSpec(401, "The email or password is incorrect."),
    ErrorCode.AUTH_TOKEN_INVALID: ErrorSpec(401, "Please sign in to continue."),
    ErrorCode.FORBIDDEN_ACCOUNT_DISABLED: ErrorSpec(403, "This account has been disabled."),
    ErrorCode.FORBIDDEN_ACCOUNT_DELETION_PENDING: ErrorSpec(
        403, "This account is scheduled for deletion and can't be used."
    ),
    ErrorCode.FORBIDDEN_NOT_PERMITTED: ErrorSpec(403, "You don't have permission to do that."),
    ErrorCode.CONFLICT_EMAIL_ALREADY_REGISTERED: ErrorSpec(
        409, "An account with this email already exists."
    ),
    ErrorCode.ARTICLE_NOT_FOUND: ErrorSpec(404, "We couldn't find what you were looking for."),
    ErrorCode.CASE_NOT_FOUND: ErrorSpec(404, "We couldn't find what you were looking for."),
    ErrorCode.INSTITUTION_NOT_FOUND: ErrorSpec(404, "We couldn't find what you were looking for."),
    ErrorCode.CONCEPT_NOT_FOUND: ErrorSpec(404, "We couldn't find what you were looking for."),
    ErrorCode.CONFLICT_IDEMPOTENCY_KEY_REUSED: ErrorSpec(
        409, "This request key was already used for a different request."
    ),
    ErrorCode.CONFLICT_QUIZ_CHANGED: ErrorSpec(
        409, "This quiz has changed. Reload it before submitting."
    ),
    ErrorCode.CONFLICT_ASSESSMENT_NOT_AVAILABLE: ErrorSpec(
        409, "Written decisions are not available for this situation. Choose one of the options."
    ),
    # Spec v3.5 §9.3 / §34 (ADR 0016): raised by the AI Teacher and Scenario Engine.
    ErrorCode.AI_INSUFFICIENT_EVIDENCE: ErrorSpec(
        422, "I couldn't find enough source material to answer that reliably."
    ),
    ErrorCode.AI_CITATION_VALIDATION_FAILED: ErrorSpec(
        502, "I couldn't verify sources for that answer, so I'm not showing it."
    ),
    ErrorCode.AI_UPSTREAM_TIMEOUT: ErrorSpec(
        504, "The AI Teacher took too long to answer. Please try again."
    ),
    ErrorCode.AI_UNSAFE_REQUEST: ErrorSpec(None, None),
    ErrorCode.MEDIA_NOT_READY: ErrorSpec(  # 409: owner decision 2026-10-19 (spec v3.5 §9.3)
        409, "This video isn't available yet. Please check back soon."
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

# What a validation error may name (ADR 0011, contract rule C5; Phase 2
# finding #1). A field is named only by parts a declared schema could produce:
# an identifier of at most 64 ASCII characters, or a list index from 0 to 999.
# Header parameters are declared with hyphenated aliases ("x-request-thing"),
# so a header name may also contain "-". Anything else — very long, non-ASCII,
# dotted or script-like text — ends the name at the last safe part.
_SAFE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SAFE_HEADER_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
_MAX_INDEX = 999
MAX_VALIDATION_DETAILS = 20


def _safe_part(part: object, pattern: re.Pattern[str]) -> bool:
    if isinstance(part, bool):
        return False
    if isinstance(part, int):
        return 0 <= part <= _MAX_INDEX
    return isinstance(part, str) and pattern.fullmatch(part) is not None


def _field(error: dict[str, Any]) -> str:
    """The field an error is about, named only by safe parts.

    ``("query", "page_size")`` → ``"page_size"``; nested body fields keep dots.
    A key the schema does not declare (``extra_forbidden``) is the client's own
    text, so it is never repeated: the error names its location instead.
    """
    loc = tuple(error.get("loc", ()))
    if not loc:
        return "request"
    location = loc[0] if isinstance(loc[0], str) and loc[0] in _LOCATIONS else None
    if error.get("type") == "json_invalid":
        return "body"  # the location holds a character offset, not a field
    if error.get("type") == "extra_forbidden":
        return location or "body"
    pattern = _SAFE_HEADER_NAME if location == "header" else _SAFE_NAME
    named: list[str] = []
    for part in loc[1:] if location else loc:
        if not _safe_part(part, pattern):
            break
        named.append(str(part))
    return ".".join(named) or location or "request"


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
        "extra_forbidden": "contains a field that isn't allowed",
    }
    return phrases.get(kind, "is not valid")


def validation_details(exc: RequestValidationError) -> list[ErrorDetail]:
    """At most ``MAX_VALIDATION_DETAILS`` entries, each naming only a safe field."""
    errors = exc.errors()[:MAX_VALIDATION_DETAILS]
    return [ErrorDetail(field=_field(e), issue=_issue(e)) for e in errors]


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
    parse, and its security helpers produce 401 and 403. A 401 names the
    Bearer scheme (ADR 0011, contract rule C8) whatever the framework offered.
    Application code raises AppError, never HTTPException, so any other status
    here is a defect and is reported as an internal error rather than passed
    through with a code the catalog lacks.
    """
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 400:
        return error_response(ErrorCode.VALIDATION_FAILED)
    if exc.status_code == 401:
        return error_response(ErrorCode.AUTH_TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})
    if exc.status_code == 403:
        return error_response(ErrorCode.FORBIDDEN_NOT_PERMITTED)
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
