"""Request correlation identifier — §9.1 (REQ-API-001).

Every request carries or is assigned an ``X-Request-ID``, which is echoed on the
response and is the join key for logs and error envelopes. Phase 2 builds
structured logging and the error taxonomy on top of this; Phase 0 needs it so no
endpoint can emit an envelope without a ``request_id``.
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"
_MAX_INBOUND_LENGTH = 64

_request_id: ContextVar[str] = ContextVar("request_id", default="")


def get_request_id() -> str:
    """The current request's id, or an empty string outside a request."""
    return _request_id.get()


def _normalise(inbound: str | None) -> str:
    """Accept a caller-supplied id only if it is short and printable.

    An inbound header is untrusted input (REQ-SEC-012): it is echoed into
    responses and logs, so it is length-capped and rejected if it carries
    anything that could forge a log line.
    """
    if not inbound:
        return str(uuid.uuid4())
    candidate = inbound.strip()
    if not candidate or len(candidate) > _MAX_INBOUND_LENGTH:
        return str(uuid.uuid4())
    if not all(char.isalnum() or char in "-_." for char in candidate):
        return str(uuid.uuid4())
    return candidate


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Assigns a request id, exposes it to the handler, echoes it back."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _normalise(request.headers.get(REQUEST_ID_HEADER))
        token = _request_id.set(request_id)
        try:
            response = await call_next(request)
        finally:
            _request_id.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
