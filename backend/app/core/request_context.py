"""Request correlation and the access log — §9.1 (REQ-API-001), REQ-OBS-002.

Every request carries or is assigned an ``X-Request-ID``. It is echoed on every
response — success or error, including a 500 — is copied into every error
envelope, and appears on every log line written while the request is handled.

This is pure ASGI rather than ``BaseHTTPMiddleware``: the request state lives in
one object set for the whole request, so code running in a worker thread or a
later middleware sees the same id, and the error code a handler records is
visible to the access log written here.
"""

from __future__ import annotations

import logging
import string
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
_MAX_INBOUND_LENGTH = 64
# ASCII only. ``str.isalnum`` would also admit Unicode letters and digits.
_INBOUND_ID_CHARS = frozenset(string.ascii_letters + string.digits + "-_.")
_MAX_LOGGED_PATH = 256

_access_log = logging.getLogger("app.access")


@dataclass(slots=True)
class _RequestState:
    request_id: str
    error_code: str | None = None


_state: ContextVar[_RequestState | None] = ContextVar("request_state", default=None)


def get_request_id() -> str:
    """The current request's id, or an empty string outside a request."""
    state = _state.get()
    return state.request_id if state else ""


def record_error_code(code: str) -> None:
    """Note the error code of the response being built, for the access log."""
    state = _state.get()
    if state is not None:
        state.error_code = code


def _normalise(inbound: str | None) -> str:
    """Accept a caller-supplied id only if it is 1–64 characters of ``[A-Za-z0-9-_.]``.

    An inbound header is untrusted input (REQ-SEC-012): it is echoed into
    responses and logs, so it is length-capped and rejected if it carries
    anything that could forge a log line. A rejected id is replaced, not
    refused: the request proceeds under a fresh UUIDv4.
    """
    if not inbound:
        return str(uuid.uuid4())
    candidate = inbound.strip()
    if not candidate or len(candidate) > _MAX_INBOUND_LENGTH:
        return str(uuid.uuid4())
    if not all(char in _INBOUND_ID_CHARS for char in candidate):
        return str(uuid.uuid4())
    return candidate


def _inbound_id(scope: Scope) -> str | None:
    for name, value in scope["headers"]:
        if name == b"x-request-id":
            return str(value.decode("latin-1"))
    return None


class RequestContextMiddleware:
    """Assigns the request id, echoes it, and writes one access-log line.

    The access line carries method, path (never the query string, which may
    hold user input), status, latency and error code. Headers and bodies are
    never logged (REQ-OBS-003).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = _RequestState(request_id=_normalise(_inbound_id(scope)))
        token = _state.set(state)
        started_at = time.perf_counter()
        status_code: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = state.request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            # Only reachable if a response had already started when the
            # failure happened; the error boundary handles every other case.
            state.error_code = state.error_code or "INTERNAL_ERROR"
            raise
        finally:
            latency_ms = (time.perf_counter() - started_at) * 1000
            final_status = status_code if status_code is not None else 500
            _access_log.log(
                logging.ERROR if final_status >= 500 else logging.INFO,
                "http_request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"][:_MAX_LOGGED_PATH],
                    "status_code": final_status,
                    "latency_ms": round(latency_ms, 2),
                    "error_code": state.error_code,
                },
            )
            _state.reset(token)
