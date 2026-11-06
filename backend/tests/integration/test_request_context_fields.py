"""Per-request log identity and rate-limit headers — REQ-OBS-002, ADR 0011 (C4,
C6; S4-D3, S4-D6, S4-D7).

No production route identifies a user or runs a limiter yet, so probe routes
that exist only in this module stand in for the endpoints that will. They are
added to an app built here; ``create_app()`` itself never exposes them, which
the route-table tests at the end check.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Annotated

import pytest
from fastapi import APIRouter, FastAPI, Query
from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Environment, LogLevel, Settings
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.request_context import (
    REQUEST_ID_HEADER,
    RateLimitHeaders,
    record_rate_limit,
    record_user_id_hash,
)
from app.main import create_app
from tests.conftest import (
    AUTH_TEST_SETTINGS,
    NO_ENV_FILE,
    PLACEHOLDER_DSN,
    PLACEHOLDER_REDIS_URL,
    TEST_BASE_PATH,
)

RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")

_log = logging.getLogger("app.probe")


def _probe_router(hasher: IdentifierHasher, user_id: uuid.UUID) -> APIRouter:
    probe = APIRouter()

    @probe.get("/probe/identified")
    async def identified() -> dict[str, str]:
        _log.info("before_identification")
        # The only sanctioned way in (S4-D6): the hasher, over a verified id.
        record_user_id_hash(hasher.user_id(user_id))
        _log.info("after_identification")
        return {"status": "ok"}

    @probe.get("/probe/anonymous")
    async def anonymous() -> dict[str, str]:
        _log.info("anonymous_event")
        return {"status": "ok"}

    @probe.get("/probe/limited/allowed")
    async def allowed() -> dict[str, str]:
        record_rate_limit(RateLimitHeaders(limit=10, remaining=7, reset_seconds=42))
        return {"status": "ok"}

    @probe.get("/probe/limited/refused")
    async def refused() -> None:
        # The limiter admitted the request; a later check refused it.
        record_rate_limit(RateLimitHeaders(limit=10, remaining=6, reset_seconds=41))
        raise AppError(ErrorCode.AUTH_TOKEN_INVALID)

    @probe.get("/probe/limited/exceeded")
    async def exceeded() -> None:
        record_rate_limit(RateLimitHeaders(limit=10, remaining=0, reset_seconds=30))
        raise AppError(ErrorCode.RATE_LIMITED, headers={"Retry-After": "30"})

    @probe.get("/probe/unlimited")
    async def unlimited() -> dict[str, str]:
        return {"status": "ok"}

    @probe.get("/probe/unlimited/refused")
    async def unlimited_refused() -> None:
        raise AppError(ErrorCode.AUTH_TOKEN_INVALID)

    @probe.get("/probe/unlimited/validated")
    async def validated(count: Annotated[int, Query(ge=1)]) -> dict[str, int]:
        return {"count": count}

    return probe


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
async def probe(settings: Settings, user_id: uuid.UUID) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.include_router(_probe_router(IdentifierHasher(settings), user_id))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def _log_lines(output: str) -> Iterator[dict[str, object]]:
    for line in output.splitlines():
        if line.startswith("{"):
            yield json.loads(line)


def _events(output: str) -> dict[str, dict[str, object]]:
    return {str(line["event"]): line for line in _log_lines(output)}


# ------------------------------------------------ user_id_hash (REQ-OBS-002)


async def test_every_line_after_identification_carries_the_hash(
    probe: AsyncClient,
    settings: Settings,
    user_id: uuid.UUID,
    capsys: pytest.CaptureFixture[str],
) -> None:
    response = await probe.get("/probe/identified")

    assert response.status_code == 200
    output = capsys.readouterr().out
    events = _events(output)
    expected = IdentifierHasher(settings).user_id(user_id)
    assert events["before_identification"]["user_id_hash"] is None
    assert events["after_identification"]["user_id_hash"] == expected
    assert events["http_request"]["user_id_hash"] == expected  # the access log too
    # Never the raw id, in any form.
    assert str(user_id) not in output
    assert user_id.hex not in output


async def test_an_unidentified_request_logs_a_null_hash(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    await probe.get("/probe/anonymous")

    events = _events(capsys.readouterr().out)
    assert events["anonymous_event"]["user_id_hash"] is None
    assert events["http_request"]["user_id_hash"] is None


async def test_the_hash_does_not_outlive_its_request(
    probe: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    await probe.get("/probe/identified")
    capsys.readouterr()

    await probe.get("/probe/anonymous")

    events = _events(capsys.readouterr().out)
    assert events["anonymous_event"]["user_id_hash"] is None
    assert events["http_request"]["user_id_hash"] is None
    _log.info("outside_any_request")
    assert _events(capsys.readouterr().out)["outside_any_request"]["user_id_hash"] is None


# ------------------------------------------- X-RateLimit-* (ADR 0011, C6)


@pytest.mark.parametrize(
    ("path", "status", "expected"),
    [
        ("/probe/limited/allowed", 200, ("10", "7", "42")),
        ("/probe/limited/refused", 401, ("10", "6", "41")),
        ("/probe/limited/exceeded", 429, ("10", "0", "30")),
    ],
)
async def test_a_limited_request_carries_the_limiter_decision(
    probe: AsyncClient, path: str, status: int, expected: tuple[str, str, str]
) -> None:
    response = await probe.get(path)

    assert response.status_code == status
    assert tuple(response.headers[name] for name in RATE_LIMIT_HEADERS) == expected
    assert response.headers[REQUEST_ID_HEADER]


async def test_a_rate_limited_response_keeps_retry_after_and_the_envelope(
    probe: AsyncClient,
) -> None:
    response = await probe.get("/probe/limited/exceeded")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert response.headers["X-RateLimit-Remaining"] == "0"


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/probe/unlimited", 200),
        ("/probe/unlimited/refused", 401),
        ("/probe/unlimited/validated?count=0", 400),
        ("/probe/nowhere", 404),
        (f"{TEST_BASE_PATH}/health/live", 200),
    ],
)
async def test_a_request_the_limiter_did_not_see_has_no_rate_limit_headers(
    probe: AsyncClient, path: str, status: int
) -> None:
    response = await probe.get(path)

    assert response.status_code == status
    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)


async def test_a_limiter_decision_does_not_leak_into_the_next_request(
    probe: AsyncClient,
) -> None:
    assert "X-RateLimit-Limit" in (await probe.get("/probe/limited/allowed")).headers

    response = await probe.get("/probe/unlimited")

    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)


# ---------------------------------------- the production route table (C4)


def _settings_for(env: Environment) -> Settings:
    return Settings(
        app_env=env,
        log_level=LogLevel.INFO,
        api_base_path=TEST_BASE_PATH,
        database_url=PLACEHOLDER_DSN,
        db_pool_size=1,
        db_max_overflow=0,
        redis_url=SecretStr(PLACEHOLDER_REDIS_URL),
        **AUTH_TEST_SETTINGS,
        **NO_ENV_FILE,
    )


def _route_table(app: FastAPI) -> set[tuple[str | None, frozenset[str]]]:
    """Every route the app serves, routers it includes flattened."""
    return {
        (context.path, frozenset(context.methods or ()))
        for context in iter_route_contexts(app.routes)
    }


_HEALTH = {
    (f"{TEST_BASE_PATH}/health/live", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/health/ready", frozenset({"GET"})),
}
_AUTH = {
    (f"{TEST_BASE_PATH}/auth/register", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/auth/login", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/auth/refresh", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/auth/deletion/cancel", frozenset({"POST"})),  # §47.1
    (f"{TEST_BASE_PATH}/auth/logout", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/auth/me", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/auth/me/export", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/auth/me", frozenset({"PATCH"})),
    (f"{TEST_BASE_PATH}/auth/me", frozenset({"DELETE"})),
}
_ARTICLES = {  # Phase 5 content reads (§9.8, ADR 0012)
    (f"{TEST_BASE_PATH}/articles", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/articles/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/cases", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/cases/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/institutions", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/institutions/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/concepts", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/concepts/{{id}}", frozenset({"GET"})),
}
_LEARN = {  # Phase 6 Learn reads (ADR 0013, "API contract")
    (f"{TEST_BASE_PATH}/learn/modules", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/learn/modules/{{id}}", frozenset({"GET"})),
    # whole-Constitution Learn (ADR 0019)
    (f"{TEST_BASE_PATH}/constitution", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/offline", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/units/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/articles/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/articles/{{id}}/explanation", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/units/{{id}}/explanation", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/constitution/search", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/bookmarks", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/bookmarks/{{content_type}}/{{id}}", frozenset({"PUT"})),
    (f"{TEST_BASE_PATH}/bookmarks/{{content_type}}/{{id}}", frozenset({"DELETE"})),
    # Constitution Amendment Acts (migration 0014, proposed)
    (f"{TEST_BASE_PATH}/amendment-acts", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/amendment-acts/search", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/amendment-acts/offline", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/amendment-acts/bookmarks", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/amendment-acts/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/amendment-acts/{{id}}/bookmark", frozenset({"PUT"})),
    (f"{TEST_BASE_PATH}/amendment-acts/{{id}}/bookmark", frozenset({"DELETE"})),
}
_PROGRESS = {  # Phase 6 progress, XP and quiz (§9.7)
    (f"{TEST_BASE_PATH}/progress/events", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/progress", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/gamification/summary", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/quizzes", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/quizzes/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/quizzes/{{id}}/attempts", frozenset({"POST"})),
}
_ROLE_PLAY = {  # ADR 0015 (§9.7)
    (f"{TEST_BASE_PATH}/role-play/roles", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/role-play/scenarios", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/role-play/sessions/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/role-play/sessions", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/role-play/sessions/{{id}}/decisions", frozenset({"POST"})),
    # ADR 0018: written decisions (registered in §9.7; off by default at run time).
    (f"{TEST_BASE_PATH}/role-play/sessions/{{id}}/custom-decisions", frozenset({"POST"})),
}
_AI_TEACHER = {  # spec v3.5 §9.7 (ADR 0016)
    (f"{TEST_BASE_PATH}/ai-teacher/messages", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/ai-teacher/threads", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/ai-teacher/threads/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/ai-teacher/threads/{{id}}", frozenset({"DELETE"})),
    (f"{TEST_BASE_PATH}/ai-teacher/messages/{{id}}/report", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/ai-teacher/documents", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/ai-teacher/documents", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/ai-teacher/documents/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/ai-teacher/documents/{{id}}", frozenset({"DELETE"})),
}
_SCENARIOS = {  # §9.7 scenario endpoints (proposed D7 gates what they serve)
    (f"{TEST_BASE_PATH}/scenarios", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/scenarios/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/scenarios/analyze", frozenset({"POST"})),
}
_VIDEOS = {  # §9.7 video endpoints
    (f"{TEST_BASE_PATH}/videos", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/videos/{{id}}", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/videos/{{id}}/playback", frozenset({"POST"})),
    (f"{TEST_BASE_PATH}/videos/{{id}}/progress", frozenset({"PUT"})),
    (f"{TEST_BASE_PATH}/videos/{{id}}/captions", frozenset({"GET"})),
    (f"{TEST_BASE_PATH}/videos/{{id}}/transcript", frozenset({"GET"})),
}
_DOCS = {
    ("/openapi.json", frozenset({"GET", "HEAD"})),
    ("/docs", frozenset({"GET", "HEAD"})),
    ("/docs/oauth2-redirect", frozenset({"GET", "HEAD"})),
}


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        (
            Environment.PRODUCTION,
            _HEALTH
            | _AUTH
            | _ARTICLES
            | _LEARN
            | _PROGRESS
            | _ROLE_PLAY
            | _AI_TEACHER
            | _SCENARIOS
            | _VIDEOS,
        ),
        (
            Environment.STAGING,
            _HEALTH
            | _AUTH
            | _ARTICLES
            | _LEARN
            | _PROGRESS
            | _ROLE_PLAY
            | _AI_TEACHER
            | _SCENARIOS
            | _VIDEOS
            | _DOCS,
        ),
        (
            Environment.DEVELOPMENT,
            _HEALTH
            | _AUTH
            | _ARTICLES
            | _LEARN
            | _PROGRESS
            | _ROLE_PLAY
            | _AI_TEACHER
            | _SCENARIOS
            | _VIDEOS
            | _DOCS,
        ),
    ],
)
def test_create_app_exposes_exactly_the_allowed_routes(
    env: Environment, expected: set[tuple[str | None, frozenset[str]]]
) -> None:
    """Every route ``create_app()`` serves is listed here; a probe never is."""
    table = _route_table(create_app(_settings_for(env)))

    assert table == expected
    assert not any("probe" in str(path) for path, _ in table)


@pytest.mark.parametrize(
    "path", ["/probe/identified", "/probe/limited/allowed", "/probe/limited/exceeded"]
)
async def test_create_app_serves_no_probe(client: AsyncClient, path: str) -> None:
    response = await client.get(path)

    assert response.status_code == 404
    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)
