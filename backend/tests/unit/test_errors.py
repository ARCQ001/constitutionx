"""Error catalog and boundary — §9.3 (REQ-API-004), REQ-API-005, §34
(REQ-ERR-001, REQ-ERR-002), REQ-API-003.
"""

from __future__ import annotations

import re

import pytest
from fastapi.exceptions import RequestValidationError
from starlette.types import Message, Receive, Scope, Send

from app.core.errors import (
    CATALOG,
    AppError,
    ErrorBoundaryMiddleware,
    ErrorCode,
    error_response,
    is_reserved,
    validation_details,
)

# §9.3, prefix → status. METHOD_NOT_ALLOWED has no row: see the gap test below.
_PREFIX_STATUS = {
    "VALIDATION_": 400,
    "AUTH_": 401,
    "FORBIDDEN_": 403,
    "CONFLICT_": 409,
    "UNPROCESSABLE_": 422,
}
_EXACT_STATUS = {
    "RATE_LIMITED": 429,
    "INTERNAL_ERROR": 500,
    "UPSTREAM_UNAVAILABLE": 503,
    # Spec v3.5 §9.3 (ADR 0016)
    "AI_INSUFFICIENT_EVIDENCE": 422,
    "AI_CITATION_VALIDATION_FAILED": 502,
    "AI_UPSTREAM_TIMEOUT": 504,
    # Owner decision 2026-10-19: only for callers allowed to see the video's state.
    "MEDIA_NOT_READY": 409,
}

# §34, verbatim.
_SPEC_MESSAGES = {
    ErrorCode.INTERNAL_ERROR: "Something went wrong on our side. Please try again.",
    ErrorCode.UPSTREAM_UNAVAILABLE: (
        "The learning service is temporarily unavailable. Please try again shortly."
    ),
    ErrorCode.AI_INSUFFICIENT_EVIDENCE: (
        "I couldn't find enough source material to answer that reliably."
    ),
    ErrorCode.AI_CITATION_VALIDATION_FAILED: (
        "I couldn't verify sources for that answer, so I'm not showing it."
    ),
    ErrorCode.AI_UPSTREAM_TIMEOUT: "The AI Teacher took too long to answer. Please try again.",
    ErrorCode.RATE_LIMITED: "You've made a lot of requests. Please wait a moment and try again.",
    ErrorCode.CONFLICT_INVALID_TRANSITION: "That option isn't available at this step.",
    ErrorCode.AUTH_SESSION_EXPIRED: "Your session expired. Please sign in again.",
    ErrorCode.MEDIA_NOT_READY: "This video isn't available yet. Please check back soon.",
    ErrorCode.MEDIA_URL_EXPIRED: "Playback link expired. Tap play again.",
    ErrorCode.ARTICLE_NOT_FOUND: "We couldn't find what you were looking for.",  # v3.3
    ErrorCode.CASE_NOT_FOUND: "We couldn't find what you were looking for.",
    ErrorCode.INSTITUTION_NOT_FOUND: "We couldn't find what you were looking for.",
    ErrorCode.CONCEPT_NOT_FOUND: "We couldn't find what you were looking for.",
}

# Spec v3.5 (ADR 0016) gave three of them a §9.3 status; these remain reserved.
_REQ_API_005 = {
    ErrorCode.AI_UNSAFE_REQUEST,
    ErrorCode.MEDIA_URL_EXPIRED,
}


def _spec_status(code: str) -> int | None:
    if code in _EXACT_STATUS:
        return _EXACT_STATUS[code]
    if code.endswith("_NOT_FOUND"):
        return 404
    return next((s for p, s in _PREFIX_STATUS.items() if code.startswith(p)), None)


def test_every_code_is_catalogued() -> None:
    assert set(CATALOG) == set(ErrorCode)


def test_every_code_value_is_its_name() -> None:
    """Including AUTH_TOKEN_INVALID, whose value comes from auto()."""
    assert [code.value for code in ErrorCode] == [code.name for code in ErrorCode]


@pytest.mark.parametrize(
    "code", [c for c in ErrorCode if not is_reserved(c) and c is not ErrorCode.METHOD_NOT_ALLOWED]
)
def test_raisable_status_follows_the_section_9_3_table(code: ErrorCode) -> None:
    assert CATALOG[code].status == _spec_status(code.value)


def test_method_not_allowed_is_405_outside_the_table() -> None:
    """Recorded contract gap: §9.3 has no 405 row. The code is kept, not mapped to 404."""
    assert _spec_status(ErrorCode.METHOD_NOT_ALLOWED.value) is None
    assert CATALOG[ErrorCode.METHOD_NOT_ALLOWED].status == 405


@pytest.mark.parametrize("code", list(_SPEC_MESSAGES))
def test_messages_are_the_section_34_text(code: ErrorCode) -> None:
    assert CATALOG[code].message == _SPEC_MESSAGES[code]


# ADR 0011 (K2): the Phase 4 authentication codes, status and wording verbatim.
_ADR_0011 = {
    ErrorCode.AUTH_INVALID_CREDENTIALS: (401, "The email or password is incorrect."),
    ErrorCode.AUTH_TOKEN_INVALID: (401, "Please sign in to continue."),
    ErrorCode.FORBIDDEN_ACCOUNT_DISABLED: (403, "This account has been disabled."),
    ErrorCode.FORBIDDEN_ACCOUNT_DELETION_PENDING: (
        403,
        "This account is scheduled for deletion and can't be used.",
    ),
    ErrorCode.FORBIDDEN_NOT_PERMITTED: (403, "You don't have permission to do that."),
    ErrorCode.CONFLICT_EMAIL_ALREADY_REGISTERED: (
        409,
        "An account with this email already exists.",
    ),
}


@pytest.mark.parametrize("code", list(_ADR_0011))
def test_the_auth_codes_have_the_adr_0011_status_and_message(code: ErrorCode) -> None:
    status, message = _ADR_0011[code]

    assert (CATALOG[code].status, CATALOG[code].message) == (status, message)
    assert _spec_status(code.value) == status  # §9.3 prefix table


@pytest.mark.parametrize("code", list(_ADR_0011))
def test_the_auth_codes_are_raisable(code: ErrorCode) -> None:
    assert not is_reserved(code)
    response = error_response(code)

    assert response.status_code == _ADR_0011[code][0]
    assert f'"code":"{code.value}"'.encode() in response.body


def test_every_auth_code_is_listed_in_adr_0011() -> None:
    """No auth or account code exists without its ADR 0011 wording."""
    auth_like = {c for c in ErrorCode if c.value.startswith(("AUTH_", "FORBIDDEN_"))}

    assert auth_like - {ErrorCode.AUTH_SESSION_EXPIRED} == {
        c for c in _ADR_0011 if c is not ErrorCode.CONFLICT_EMAIL_ALREADY_REGISTERED
    }


def test_the_req_api_005_codes_are_reserved_not_raisable() -> None:
    """They have no §9.3 status yet; the phase that first raises one adds it."""
    assert {c for c in ErrorCode if is_reserved(c)} == _REQ_API_005
    for code in _REQ_API_005:
        assert CATALOG[code].status is None
        with pytest.raises(ValueError, match="reserved"):
            AppError(code)
        with pytest.raises(ValueError, match="reserved"):
            error_response(code)


def test_codes_without_a_section_34_message_have_none_invented() -> None:
    # AI_UPSTREAM_TIMEOUT gained its §34 wording in spec v3.5 (ADR 0016).
    assert CATALOG[ErrorCode.AI_UNSAFE_REQUEST].message is None


@pytest.mark.parametrize("code", [c for c in ErrorCode if CATALOG[c].message is not None])
def test_messages_are_user_safe(code: ErrorCode) -> None:
    """REQ-ERR-002: plain sentences — no codes, identifiers, paths or class names."""
    message = CATALOG[code].message
    assert message is not None
    assert message.endswith(".")
    assert code.value not in message
    assert not re.search(r"[_/\\<>{}]|Error\b|Exception|\.py\b|\d{3}", message)


def test_app_error_carries_no_free_text() -> None:
    error = AppError(ErrorCode.CONFLICT_INVALID_TRANSITION)

    assert str(error) == "CONFLICT_INVALID_TRANSITION"
    assert error.details == []
    assert error.headers == {}


def test_error_response_outside_a_request_has_an_empty_id() -> None:
    response = error_response(ErrorCode.INTERNAL_ERROR)

    assert response.status_code == 500
    assert b'"request_id":""' in response.body


# ------------------------------------------------------------ validation text


def _details(errors: list[dict[str, object]]) -> list[tuple[str, str]]:
    return [(d.field, d.issue) for d in validation_details(RequestValidationError(errors))]


def test_validation_issue_phrases() -> None:
    assert _details(
        [
            {"type": "missing", "loc": ("query", "q"), "msg": "", "input": None},
            {"type": "greater_than", "loc": ("query", "n"), "ctx": {"gt": 0}, "input": -5},
            {"type": "less_than", "loc": ("query", "n"), "ctx": {"lt": 9}, "input": 99},
            {"type": "string_too_short", "loc": ("body", "a"), "ctx": {"min_length": 2}},
            {"type": "int_type", "loc": ("body", "b"), "input": "x"},
            {"type": "something_new", "loc": ("header", "x-thing"), "input": "secret"},
        ]
    ) == [
        ("q", "is required"),
        ("n", "must be > 0"),
        ("n", "must be < 9"),
        ("a", "must be at least 2 characters"),
        ("b", "must be a whole number"),
        ("x-thing", "is not valid"),
    ]


def test_validation_field_names() -> None:
    assert _details(
        [
            {"type": "missing", "loc": ("body", "author", "name")},
            {"type": "missing", "loc": ("body",)},
            {"type": "missing", "loc": ()},
            {"type": "missing", "loc": ("items", 0)},
        ]
    ) == [
        ("author.name", "is required"),
        ("body", "is required"),
        ("request", "is required"),
        ("items.0", "is required"),
    ]


def test_validation_never_echoes_the_input() -> None:
    rendered = repr(
        _details([{"type": "string_too_long", "loc": ("body", "t"), "input": "TOP-SECRET"}])
    )

    assert "TOP-SECRET" not in rendered


# ------------------------------------ bounded field names (ADR 0011, rule C5)

_UNSAFE_NAMES = {
    "10 KB": "k" * 10_240,
    "just over 64": "n" * 65,
    "unicode": "naïve_ключ",
    "right-to-left override": "abc‮def",
    "dotted": "profile.password",
    "script-like": "<script>alert(1)</script>",
    "leading digit": "1abc",
    "space": "has space",
    "empty": "",
    "hyphen outside a header": "x-thing",
}


@pytest.mark.parametrize("name", list(_UNSAFE_NAMES.values()), ids=list(_UNSAFE_NAMES))
def test_an_unsafe_name_falls_back_to_the_location(name: str) -> None:
    details = _details([{"type": "missing", "loc": ("body", name)}])

    assert details == [("body", "is required")]
    if name:
        assert name not in repr(details)


@pytest.mark.parametrize("name", list(_UNSAFE_NAMES.values()), ids=list(_UNSAFE_NAMES))
def test_an_unsafe_nested_name_keeps_the_safe_prefix(name: str) -> None:
    details = _details([{"type": "missing", "loc": ("body", "profile", name, "inner")}])

    assert details == [("profile", "is required")]


def test_a_64_character_identifier_is_kept() -> None:
    name = "a" * 64

    assert _details([{"type": "missing", "loc": ("body", name)}]) == [(name, "is required")]


@pytest.mark.parametrize(
    ("loc", "field"),
    [
        (("body", "items", 0), "items.0"),
        (("body", "items", 999), "items.999"),
        (("body", "items", 1000), "items"),
        (("body", "items", -1), "items"),
        (("body", "items", True), "items"),
        (("body", "items", 3, "name"), "items.3.name"),
    ],
)
def test_list_indexes_are_named_from_0_to_999(loc: tuple[object, ...], field: str) -> None:
    assert _details([{"type": "missing", "loc": loc}]) == [(field, "is required")]


def test_a_declared_header_may_be_hyphenated() -> None:
    """Header aliases are declared with hyphens; elsewhere a hyphen is unsafe."""
    assert _details([{"type": "missing", "loc": ("header", "x-client-thing")}]) == [
        ("x-client-thing", "is required")
    ]
    assert _details([{"type": "missing", "loc": ("header", "<x-evil>")}]) == [
        ("header", "is required")
    ]


@pytest.mark.parametrize(
    ("loc", "field"),
    [
        (("body", "evil_but_tidy"), "body"),
        (("body", "<script>"), "body"),
        (("body", "profile", "extra"), "body"),
        (("query", "debug"), "query"),
    ],
)
def test_an_undeclared_key_is_never_named(loc: tuple[object, ...], field: str) -> None:
    """extra_forbidden: the key is the client's own text, even when it looks tidy."""
    details = _details([{"type": "extra_forbidden", "loc": loc, "input": 1}])

    assert details == [(field, "contains a field that isn't allowed")]


def test_at_most_20_details_are_returned() -> None:
    errors: list[dict[str, object]] = [
        {"type": "int_parsing", "loc": ("body", "numbers", i)} for i in range(50)
    ]

    details = _details(errors)

    assert len(details) == 20
    assert details[0] == ("numbers.0", "must be a whole number")
    assert details[-1] == ("numbers.19", "must be a whole number")


# -------------------------------------------------------------- error boundary


class _Recorder:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    async def __call__(self, message: Message) -> None:
        self.messages.append(message)


async def _receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


_HTTP_SCOPE: Scope = {"type": "http", "method": "GET", "path": "/", "headers": []}


async def test_boundary_turns_an_early_crash_into_a_500_envelope() -> None:
    async def crashing(scope: Scope, receive: Receive, send: Send) -> None:
        raise RuntimeError("secret detail")

    sent = _Recorder()
    await ErrorBoundaryMiddleware(crashing)(_HTTP_SCOPE, _receive, sent)

    assert sent.messages[0]["status"] == 500
    assert b"INTERNAL_ERROR" in sent.messages[1]["body"]
    assert b"secret detail" not in sent.messages[1]["body"]


async def test_boundary_reraises_once_the_response_has_started() -> None:
    async def half_sent(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late")

    sent = _Recorder()
    with pytest.raises(RuntimeError, match="late"):
        await ErrorBoundaryMiddleware(half_sent)(_HTTP_SCOPE, _receive, sent)
    assert len(sent.messages) == 1


async def test_boundary_passes_non_http_scopes_through() -> None:
    seen: list[str] = []

    async def lifespan_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    await ErrorBoundaryMiddleware(lifespan_app)({"type": "lifespan"}, _receive, _Recorder())

    assert seen == ["lifespan"]
