"""Structured JSON logging — §35 (REQ-OBS-002, REQ-OBS-003).

One JSON object per line on stdout. Every line has the REQ-OBS-002 fields —
``timestamp, level, request_id, user_id_hash, module, event, latency_ms,
status_code, error_code`` — with ``null`` where a field does not apply, so the
shape never varies.

What is kept out of the logs (REQ-OBS-003):

* Fields are allow-listed. ``extra`` keys outside ``_FIELDS`` are dropped, so a
  stray ``extra={"password": ...}`` never reaches a line.
* The event text and path are passed through :func:`redact`, a safety net for
  free text. It masks ``key=value`` / ``key: value`` pairs whose key ends in a
  secret word (any namespace prefix, quoted JSON or repr forms included), whole
  ``Authorization`` and ``Cookie`` values, URL credentials, URL query strings
  (signed URLs), bearer tokens, JWTs, Google API keys and email addresses.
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
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from app.core.request_context import get_request_id, get_user_id_hash, is_user_id_hash

# Optional fields a caller may attach through ``extra``. Everything else is
# ignored. ``user_id_hash`` comes from the request context (set by
# ``record_user_id_hash``); one passed through ``extra`` is kept only if it is
# a 64-character lower-case hex hash, so a raw id can never be logged
# (REQ-OBS-003; ADR 0011, S4-D6).
_FIELDS = (
    "user_id_hash",
    "latency_ms",
    "status_code",
    "error_code",
    "method",
    "path",
    # AI and media evidence: outcomes, counts and stage timings only — never text.
    "outcome",
    "kind",
    "status",
    "generation_ms",
    "embedding_ms",
    "vector_ms",
    "other_ms",
    "model_calls",
    "embedding_calls",
    "tokens_in",
    "tokens_out",
    "thought_tokens",
    "retrieved",
)

# --- key/value redaction ----------------------------------------------------
#
# A key is matched when its name ENDS in a sensitive word, whatever namespace
# precedes it: db_password, GEMINI_API_KEY, access_token, csrftoken,
# JWT_SECRET, userPassword. A confirmation, hash, value or digit suffix is still
# sensitive (password_confirmation, password2). Plural "tokens" is deliberately
# absent, so counts such as ``max_output_tokens=1024`` stay readable.
_SENSITIVE_NAME = (
    r"[A-Za-z0-9_.-]*?"
    r"(?:passwords?|passwd|pwd|secrets?|token|credentials?"
    r"|(?:api|access|secret|private|signing|encryption)[_-]?keys?)"
    r"(?:[_.-]?(?:confirm(?:ation)?|hash|value)|[0-9]+)?"
)
# A double- or single-quoted value, honouring backslash escapes.
_QUOTED = r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'"""


def _key(name: str) -> str:
    """``name`` then ``=`` or ``:``, optionally quoted as in JSON or a repr.

    The name may not continue a longer word, and an opening quote must close.
    """
    return rf"""(?P<head>(?P<q>["']?)(?<![A-Za-z0-9_.-]){name}(?P=q)\s*[=:]\s*)"""


def _mask_value(match: re.Match[str]) -> str:
    """Keep the key and separator; replace the whole value, keeping its quotes."""
    value = match.group("value")
    quoted = len(value) > 1 and value[0] in "\"'" and value[-1] == value[0]
    quote = value[0] if quoted else ""
    return f"{match.group('head')}{quote}[REDACTED]{quote}"


_Replacement = str | Callable[[re.Match[str]], str]

_REDACTIONS: tuple[tuple[re.Pattern[str], _Replacement], ...] = (
    # URL credentials. The password may contain "/", ":" or "@", so the match
    # runs to the last "@" before whitespace; a user-only userinfo is masked too.
    (
        re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)(?:[^\s:@/]*:\S*|[^\s:@/]+)@"),
        r"\1[REDACTED]@",
    ),
    # A URL's query string can hold a signature, token or key (signed media
    # URLs, provider API keys), so it is dropped wholesale.
    (re.compile(r"(?i)\b(https?://[^\s?#]+)\?[^\s#]+"), r"\1?[REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "[REDACTED]"),
    # Authorization: the scheme AND its credentials, including comma-separated
    # auth-params (Digest), so no part of the credential survives.
    (
        re.compile(
            "(?i)"
            + _key(r"[A-Za-z0-9_.-]*?authorization")
            + rf"(?P<value>{_QUOTED}|(?:[A-Za-z][A-Za-z0-9._~+/-]*\s+)?[^\s,]+(?:\s*,\s*[^\s,]+)*)"
        ),
        _mask_value,
    ),
    # Cookie / Set-Cookie: every "; "-separated pair, not just the first.
    (
        re.compile(
            "(?i)"
            + _key(r"[A-Za-z0-9_.-]*?cookies?")
            + rf"(?P<value>{_QUOTED}|[^\s;]+(?:;\s*[^\s;]+)*)"
        ),
        _mask_value,
    ),
    (re.compile("(?i)" + _key(_SENSITIVE_NAME) + rf"(?P<value>{_QUOTED}|\S+)"), _mask_value),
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
            "user_id_hash": get_user_id_hash(),
            "module": record.name,
            "event": redact(record.getMessage()),
            "latency_ms": None,
            "status_code": None,
            "error_code": None,
        }
        for name in _FIELDS:
            value = getattr(record, name, None)
            if value is None or (name == "user_id_hash" and not is_user_id_hash(value)):
                continue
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
