"""Structured logging — §35 (REQ-OBS-002, REQ-OBS-003)."""

from __future__ import annotations

import json
import logging
import sys

import pytest
from starlette.types import Message, Receive, Scope, Send

from app.core.logging import JsonFormatter, configure_logging, redact
from app.core.request_context import RequestContextMiddleware, get_request_id
from app.core.security import SecurityHeadersMiddleware

REQUIRED = {
    "timestamp",
    "level",
    "request_id",
    "user_id_hash",
    "module",
    "event",
    "latency_ms",
    "status_code",
    "error_code",
}


# Synthetic, format-only fixtures, assembled at runtime so that no string in the
# source matches a secret scanner's pattern for a real credential.
_FAKE_JWT = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxIn0", "c2lnbmF0dXJl"])
_FAKE_GOOGLE_KEY = "AIza" + "0" * 35


def _record(msg: str = "event_name", **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def _format(record: logging.LogRecord) -> dict[str, object]:
    return dict(json.loads(JsonFormatter().format(record)))


def test_every_line_has_the_required_fields() -> None:
    line = _format(_record())

    assert set(line) == REQUIRED
    assert line["module"] == "app.test"
    assert line["event"] == "event_name"
    assert line["level"] == "INFO"
    assert str(line["timestamp"]).endswith("+00:00")
    assert line["request_id"] is None  # outside a request


def test_allow_listed_extras_are_kept_and_others_dropped() -> None:
    line = _format(
        _record(
            status_code=200, latency_ms=1.5, method="GET", **{"password": "hunter2"}, body="{...}"
        )
    )

    assert line["status_code"] == 200
    assert line["latency_ms"] == 1.5
    assert line["method"] == "GET"
    assert "password" not in line
    assert "body" not in line
    assert "hunter2" not in json.dumps(line)


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("login failed password=hunter2", "hunter2"),
        ("retry with token: abc.def", "abc.def"),
        ("API_KEY=sk-live-123", "sk-live-123"),
        ("header Authorization=Basic-xyz", "Basic-xyz"),
        ("sent Bearer eyTok3n.value", "eyTok3n.value"),
        ("dsn postgres://app:s3cret@db.internal:5432/cx", "s3cret"),
        (f"jwt {_FAKE_JWT} seen", _FAKE_JWT),
        (f"key {_FAKE_GOOGLE_KEY} used", _FAKE_GOOGLE_KEY),
        ("user fixture.learner@example.org signed in", "fixture.learner@example.org"),
        ("playing https://cdn.example.org/v/1.m3u8?X-Amz-Signature=sig123&Expires=9", "sig123"),
        ("GET https://api.example.org/v1/models?key=raw-key-value", "raw-key-value"),
    ],
)
def test_redact_masks_secrets_and_email(text: str, secret: str) -> None:
    assert secret not in redact(text)
    assert "REDACTED" in redact(text)


def test_redact_leaves_ordinary_text_alone() -> None:
    text = "readiness check postgres is down after 2.0 s"

    assert redact(text) == text


# --- PR #4 review, blocker B1: forms the first redaction rules let through ----
#
# The sensitive value is built at runtime. It is not a real credential, and no
# source line pairs a name the CI secret scan knows with a literal value.
_S = "".join(["fake", "-", "s3cr3t", "-", "value"])

# form → the exact text expected in its place: the key, separator and any quotes
# or URL parts survive; the value becomes [REDACTED].
_REVIEW_FORMS: dict[str, tuple[str, str]] = {
    "access_token": (f"access_token={_S}", "access_token=[REDACTED]"),
    "refresh_token": (f"refresh_token={_S}", "refresh_token=[REDACTED]"),
    "client_secret": (f"client_secret={_S}", "client_secret=[REDACTED]"),
    "db_password": (f"db_password={_S}", "db_password=[REDACTED]"),
    "GEMINI_API_KEY": (f"GEMINI_API_KEY={_S}", "GEMINI_API_KEY=[REDACTED]"),
    "PINECONE_API_KEY": (f"PINECONE_API_KEY={_S}", "PINECONE_API_KEY=[REDACTED]"),
    "JWT_SECRET": (f"JWT_SECRET={_S}", "JWT_SECRET=[REDACTED]"),
    "json": (f'{{"password": "{_S}"}}', '{"password": "[REDACTED]"}'),
    "python-repr": (f"{{'password': '{_S}'}}", "{'password': '[REDACTED]'}"),
    "authorization-basic": (f"Authorization: Basic {_S}", "Authorization: [REDACTED]"),
    "cookie-list": (f"Cookie: a=b; csrftoken={_S}", "Cookie: [REDACTED]"),
    "url-password-with-slash": (f"postgres://u:pa/{_S}@db", "postgres://[REDACTED]@db"),
}


@pytest.mark.parametrize(("form", "expected"), _REVIEW_FORMS.values(), ids=_REVIEW_FORMS)
def test_review_forms_are_fully_masked_and_the_rest_stays_readable(
    form: str, expected: str
) -> None:
    out = redact(f"before {form} after")

    assert _S not in out
    assert out == f"before {expected} after"


_VARIANTS: dict[str, tuple[str, str]] = {
    "camelCase": (f"userPassword: {_S}", "userPassword: [REDACTED]"),
    "header-style": (f"X-Api-Key: {_S}", "X-Api-Key: [REDACTED]"),
    "unseparated": (f"apikey={_S}", "apikey=[REDACTED]"),
    "spaced": (f"old_password = {_S}", "old_password = [REDACTED]"),
    "digit-suffix": (f"password2={_S}", "password2=[REDACTED]"),
    "confirmation": (f"password_confirmation={_S}", "password_confirmation=[REDACTED]"),
    "media-secret": (f"MEDIA_SECRET_KEY={_S}", "MEDIA_SECRET_KEY=[REDACTED]"),
    "media-access": (f"MEDIA_ACCESS_KEY={_S}", "MEDIA_ACCESS_KEY=[REDACTED]"),
    "private-key": (f"signing_private_key: {_S}", "signing_private_key: [REDACTED]"),
    "id-token": (f"id_token={_S}", "id_token=[REDACTED]"),
    "credentials": (f"service_credentials={_S}", "service_credentials=[REDACTED]"),
    "compact-json": (
        f'{{"db_password":"{_S}","user":"cx"}}',
        '{"db_password":"[REDACTED]","user":"cx"}',
    ),
    "escaped-quote": (f'{{"client_secret": "a\\"{_S}"}}', '{"client_secret": "[REDACTED]"}'),
    "bytes-repr": (f"b'api_key': b'{_S}'", "b'api_key': [REDACTED]"),
    "bearer": (f"authorization: Bearer {_S}", "authorization: [REDACTED]"),
    "proxy-auth": (f"Proxy-Authorization: Basic {_S}", "Proxy-Authorization: [REDACTED]"),
    "quoted-auth": (f"{{'Authorization': 'Basic {_S}'}}", "{'Authorization': '[REDACTED]'}"),
    "digest-auth": (
        f'Authorization: Digest username="u", response="{_S}"',
        "Authorization: [REDACTED]",
    ),
    "set-cookie": (f"Set-Cookie: session={_S}; Path=/; HttpOnly", "Set-Cookie: [REDACTED]"),
    "three-cookies": (f"cookie: a=1; b=2; sid={_S}", "cookie: [REDACTED]"),
    "password-only-url": (f"redis://:{_S}@cache:6379/0", "redis://[REDACTED]@cache:6379/0"),
    "driver-scheme": (
        f"postgresql+asyncpg://cx:{_S}@db/cx",
        "postgresql+asyncpg://[REDACTED]@db/cx",
    ),
    "at-and-slash": (f"amqp://u:p@ss/{_S}@mq:5672", "amqp://[REDACTED]@mq:5672"),
    "colon-in-password": (f"postgres://u:pa:{_S}@db/cx", "postgres://[REDACTED]@db/cx"),
    "token-as-user": (
        f"https://{_S}@git.example.org/repo.git",
        "https://[REDACTED]@git.example.org/repo.git",
    ),
}


@pytest.mark.parametrize(("form", "expected"), _VARIANTS.values(), ids=_VARIANTS)
def test_variants_of_the_review_forms_are_masked(form: str, expected: str) -> None:
    """Other spellings, quoting and separators — the fix is not input-specific."""
    out = redact(f"before {form} after")

    assert _S not in out
    assert out == f"before {expected} after"


@pytest.mark.parametrize(
    "text",
    [
        "max_output_tokens=1024 tokens_used=512",
        "rag_context_token_budget=4000",
        "authority: Fixture authority",
        "secret_scan passed",
        "password reset requested for account",
        "Authorization failed for this request",
        "Uvicorn running on http://127.0.0.1:8823 (Press CTRL+C to quit)",
        "GET /api/v1/articles/12 completed",
    ],
)
def test_redaction_stays_narrow(text: str) -> None:
    """Token counts, domain words and prose without a value are not masked."""
    assert redact(text) == text


def test_redaction_applies_to_formatted_log_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("app.test").warning(
        "loaded %s with %s", f"GEMINI_API_KEY={_S}", f"Cookie: sid={_S}"
    )

    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert _S not in json.dumps(line)
    assert line["event"] == "loaded GEMINI_API_KEY=[REDACTED] with Cookie: [REDACTED]"


def test_event_and_path_are_redacted() -> None:
    line = _format(_record("user a@b.example failed", path="/users/a@b.example"))

    assert "a@b.example" not in json.dumps(line)


def test_exceptions_log_type_and_frames_but_not_the_message() -> None:
    try:
        raise ConnectionError("password=hunter2 host=db.internal")
    except ConnectionError:
        record = _record()
        record.exc_info = sys.exc_info()

    line = _format(record)

    assert line["exc_type"] == "ConnectionError"
    assert isinstance(line["stack"], list)
    assert "test_exceptions_log_type_and_frames" in line["stack"][0]
    assert "db.internal" not in json.dumps(line)


def test_configure_logging_is_idempotent_and_keeps_foreign_handlers() -> None:
    root = logging.getLogger()
    foreign = logging.NullHandler()
    root.addHandler(foreign)
    try:
        configure_logging("WARNING")
        configure_logging("INFO")

        ours = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
        assert len(ours) == 1
        assert foreign in root.handlers
        assert root.level == logging.INFO
        assert logging.getLogger("uvicorn.error").propagate
        assert not logging.getLogger("uvicorn").handlers
    finally:
        root.removeHandler(foreign)


def test_handler_writes_one_json_line_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logging.getLogger("app.test").warning("something_happened")

    lines = capsys.readouterr().out.strip().splitlines()
    assert json.loads(lines[-1])["event"] == "something_happened"


def test_a_failing_stream_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Broken:
        def write(self, _: str) -> int:
            raise OSError("disk full")

        def flush(self) -> None:
            return None

    configure_logging("INFO")
    monkeypatch.setattr(sys, "stdout", _Broken())
    monkeypatch.setattr(logging, "raiseExceptions", False)

    logging.getLogger("app.test").error("still_fine")  # must not raise


# -------------------------------------------------- middleware scope handling


async def _receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


async def _discard(message: Message) -> None:
    return None


@pytest.mark.parametrize("middleware", [RequestContextMiddleware, SecurityHeadersMiddleware])
async def test_middleware_passes_non_http_scopes_through(middleware: type) -> None:
    seen: list[str] = []

    async def lifespan_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    await middleware(lifespan_app)({"type": "lifespan"}, _receive, _discard)

    assert seen == ["lifespan"]


async def test_request_id_is_cleared_after_the_request() -> None:
    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        assert get_request_id() == "scoped-id"
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-request-id", b"scoped-id")],
    }
    await RequestContextMiddleware(app)(scope, _receive, _discard)

    assert get_request_id() == ""


async def test_access_log_records_a_crash_after_the_response_started(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late")

    scope: Scope = {"type": "http", "method": "GET", "path": "/stream", "headers": []}
    with pytest.raises(RuntimeError):
        await RequestContextMiddleware(app)(scope, _receive, _discard)

    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["event"] == "http_request"
    assert line["status_code"] == 200
    assert line["error_code"] == "INTERNAL_ERROR"


async def test_access_log_reports_500_when_no_response_was_sent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        raise RuntimeError("before any response")

    scope: Scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
    with pytest.raises(RuntimeError):
        await RequestContextMiddleware(app)(scope, _receive, _discard)

    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["status_code"] == 500
    assert line["level"] == "ERROR"
