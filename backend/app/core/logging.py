"""Structured JSON logging — §35 (REQ-OBS-002, REQ-OBS-003).

One JSON object per line on stdout. Every line has the REQ-OBS-002 fields —
``timestamp, level, request_id, user_id_hash, module, event, latency_ms,
status_code, error_code`` — with ``null`` where a field does not apply, so the
shape never varies.

What is kept out of the logs (REQ-OBS-003):

* Fields are allow-listed. ``extra`` keys outside ``_FIELDS`` are dropped, so a
  stray ``extra={"password": ...}`` never reaches a line.
* The event text and path are passed through :func:`redact`, which masks
  credential assignments, bearer tokens, URL credentials, URL query strings
  (signed URLs), JWTs, Google API keys and email addresses.
* An exception is logged as its type and stack frames only. Its message is
  omitted because provider errors routinely embed hosts, DSNs and secrets.
* Uvicorn's own access log is switched off: it records the client address and
  the full query string. :mod:`app.core.request_context` writes the access line
  instead, without either.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from datetime import UTC, datetime
from typing import Any

from app.core.request_context import get_request_id

# Optional fields a caller may attach through ``extra``. Everything else is
# ignored. ``user_id_hash`` is only ever a hash (REQ-OBS-003); nothing sets it
# until authentication exists (Phase 4).
_FIELDS = ("user_id_hash", "latency_ms", "status_code", "error_code", "method", "path")

_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1[REDACTED]@"),
    # A URL's query string can hold a signature, token or key (signed media
    # URLs, provider API keys), so it is dropped wholesale.
    (re.compile(r"(?i)\b(https?://[^\s?#]+)\?[^\s#]+"), r"\1?[REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key"
            r"|authorization|cookie)(\s*[=:]\s*)\S+"
        ),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)

_HANDLER_MARK = "_constitutionx_handler"


def redact(text: str) -> str:
    """Mask secrets and personal data a log message might carry."""
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


class JsonFormatter(logging.Formatter):
    """Renders a record as one JSON object with the REQ-OBS-002 fields."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "request_id": get_request_id() or None,
            "user_id_hash": None,
            "module": record.name,
            "event": redact(record.getMessage()),
            "latency_ms": None,
            "status_code": None,
            "error_code": None,
        }
        for name in _FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                entry[name] = redact(value) if isinstance(value, str) else value
        if record.exc_info and record.exc_info[0] is not None:
            exc_type, _, tb = record.exc_info
            entry["exc_type"] = exc_type.__name__
            entry["stack"] = [
                f"{frame.filename}:{frame.lineno} in {frame.name}"
                for frame in traceback.extract_tb(tb)
            ]
        return json.dumps(entry, ensure_ascii=False, default=str)


class _StdoutHandler(logging.Handler):
    """Writes to whatever ``sys.stdout`` is at emit time.

    Resolving the stream per record, rather than binding it once, keeps output
    correct when a test runner or supervisor swaps stdout after startup.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            sys.stdout.write(self.format(record) + "\n")
            sys.stdout.flush()
        except Exception:  # noqa: BLE001 — logging must never raise into a request
            self.handleError(record)


def configure_logging(level: str) -> None:
    """Route all logging through one JSON handler. Safe to call repeatedly."""
    root = logging.getLogger()
    for handler in [h for h in root.handlers if getattr(h, _HANDLER_MARK, False)]:
        root.removeHandler(handler)

    handler = _StdoutHandler()
    handler.setFormatter(JsonFormatter())
    setattr(handler, _HANDLER_MARK, True)
    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorn's server messages go through the JSON handler like everything
    # else; its access log is silenced entirely.
    for name in ("uvicorn", "uvicorn.error"):
        server_logger = logging.getLogger(name)
        server_logger.handlers.clear()
        server_logger.propagate = True
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.clear()
    uvicorn_access.propagate = False
    uvicorn_access.disabled = True
