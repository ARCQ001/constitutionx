"""Progress, gamification and quiz request boundaries — no database, no Redis.

A request without a session is 401 before anything else is looked at. With the
principal supplied, every malformed request is 400 ``VALIDATION_FAILED``, naming the
field but never echoing the value, before any service, query or rate limit runs (the
app's database and Redis are placeholders that nothing ever reaches here).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.auth.dependencies import current_principal
from app.core.config import Settings
from app.core.tokens import TokenClaims, TokenType
from app.main import create_app
from app.services.auth_service import Principal

EVENTS = "/api/v1/progress/events"
PROGRESS = "/api/v1/progress"
SUMMARY = "/api/v1/gamification/summary"
QUIZZES = "/api/v1/quizzes"
KEY = {"Idempotency-Key": "c0ffee00-key-0001"}
UNTRUSTED = "do-not-echo-me-1234567890"


def _principal() -> Principal:
    now = int(time.time())
    return Principal(
        TokenClaims(
            sub=uuid.uuid4(), jti=uuid.uuid4(), iat=now, exp=now + 900, type=TokenType.ACCESS
        )
    )


@pytest.fixture
async def signed_in(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.dependency_overrides[current_principal] = _principal
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _event(**changes: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": str(uuid.uuid4()),
        "event_type": "completed",
        "module": "learn",
        "content_type": "learn_module",
        "content_id": str(uuid.uuid4()),
        "occurred_at": "2026-10-12T08:00:00Z",
        "properties": {},
    }
    event.update(changes)
    return {k: v for k, v in event.items() if v is not ...}


def _submission(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "version": "0" * 64,
        "answers": [{"question_id": str(uuid.uuid4()), "option_ids": ["a"]}],
    }
    body.update(changes)
    return body


def _fields(response: Any) -> list[str]:
    assert response.status_code == 400, response.text
    assert response.headers["Cache-Control"] == "no-store"
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert UNTRUSTED not in response.text
    return [detail["field"] for detail in error["details"]]


# ------------------------------------------------------------- unauthenticated


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", EVENTS, _event()),
        ("GET", PROGRESS, None),
        ("GET", SUMMARY, None),
        ("GET", QUIZZES, None),
        ("GET", f"{QUIZZES}/{uuid.uuid4()}", None),
        ("POST", f"{QUIZZES}/{uuid.uuid4()}/attempts", _submission()),
    ],
)
async def test_every_route_is_401_without_a_session(
    client: AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = await client.request(method, path, json=body, headers=KEY)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"


async def test_a_bad_session_wins_over_a_bad_body(client: AsyncClient) -> None:
    response = await client.post(
        EVENTS, json={"user_id": UNTRUSTED}, headers={"Idempotency-Key": "x"}
    )

    assert response.status_code == 401


# ------------------------------------------------------------- Idempotency-Key


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Idempotency-Key": "short"},
        {"Idempotency-Key": "has space-in-it"},
        {"Idempotency-Key": "k" * 129},
    ],
)
@pytest.mark.parametrize("path", [EVENTS, f"{QUIZZES}/{uuid.uuid4()}/attempts"])
async def test_a_missing_or_malformed_key_is_400(
    signed_in: AsyncClient, headers: dict[str, str], path: str
) -> None:
    body = _event() if path == EVENTS else _submission()

    assert "Idempotency-Key" in _fields(await signed_in.post(path, json=body, headers=headers))


async def test_a_repeated_key_header_is_400(signed_in: AsyncClient) -> None:
    headers = [("Idempotency-Key", "c0ffee00-key-0001"), ("Idempotency-Key", "c0ffee00-key-0002")]

    response = await signed_in.post(EVENTS, json=_event(), headers=headers)

    assert _fields(response) == ["Idempotency-Key"]


# ------------------------------------------------------------- progress events


@pytest.mark.parametrize(
    "body",
    [
        _event(user_id=UNTRUSTED),  # identity comes from the session only
        _event(xp=UNTRUSTED),  # no client-supplied reward
        _event(properties={"note": UNTRUSTED}),  # REQ-PRG-005: no key is allowed
        _event(module="articles"),  # does not serve learn_module
        _event(content_type="quiz", module="quiz"),  # quiz progress comes from attempts
        _event(content_type="video", module="visual_learning"),
        _event(event_type="abandoned"),
        _event(occurred_at="2026-10-12T08:00:00"),  # naive
        _event(content_id=UNTRUSTED),
        _event(event_id=...),
        _event(content_id=...),
    ],
)
async def test_a_malformed_event_is_400_without_echo(
    signed_in: AsyncClient, body: dict[str, Any]
) -> None:
    assert _fields(await signed_in.post(EVENTS, json=body, headers=KEY))


async def test_progress_takes_only_page_page_size_and_content_type(
    signed_in: AsyncClient,
) -> None:
    assert _fields(await signed_in.get(PROGRESS, params={"user_id": UNTRUSTED})) == ["query"]
    assert _fields(await signed_in.get(PROGRESS, params={"content_type": "video"})) == [
        "content_type"
    ]
    assert _fields(await signed_in.get(PROGRESS, params={"page_size": 101})) == ["page_size"]


async def test_the_summary_takes_no_parameters(signed_in: AsyncClient) -> None:
    assert _fields(await signed_in.get(SUMMARY, params={"user_id": UNTRUSTED})) == ["query"]


# ------------------------------------------------------------- quizzes


async def test_quiz_reads_validate_paging_and_ids(signed_in: AsyncClient) -> None:
    assert _fields(await signed_in.get(QUIZZES, params={"topic": UNTRUSTED})) == ["query"]
    assert _fields(await signed_in.get(f"{QUIZZES}/{UNTRUSTED}")) == ["id"]


@pytest.mark.parametrize(
    "body",
    [
        _submission(score=100),  # REQ-QZ-003: never accepted
        _submission(version="not-a-digest"),
        _submission(answers=[]),
        _submission(answers=[{"question_id": str(uuid.uuid4())}]),  # neither kind
        _submission(
            answers=[{"question_id": str(uuid.uuid4()), "option_ids": ["a"], "boolean": True}]
        ),
        _submission(answers=[{"question_id": str(uuid.uuid4()), "boolean": "true"}]),  # strict
        _submission(answers=[{"question_id": str(uuid.uuid4()), "option_ids": ["a", "a"]}]),
        _submission(answers=[{"question_id": str(uuid.uuid4()), "option_ids": []}]),
        _submission(answers=[{"question_id": str(uuid.uuid4()), "option_ids": [UNTRUSTED * 4]}]),
        _submission(
            answers=[{"question_id": str(uuid.uuid4()), "is_correct": True, "boolean": True}]
        ),
    ],
)
async def test_a_malformed_submission_is_400_without_echo(
    signed_in: AsyncClient, body: dict[str, Any]
) -> None:
    path = f"{QUIZZES}/{uuid.uuid4()}/attempts"

    assert _fields(await signed_in.post(path, json=body, headers=KEY))
