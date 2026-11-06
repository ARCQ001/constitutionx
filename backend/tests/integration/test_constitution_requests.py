"""Whole-Constitution Learn request boundaries — no database, no Redis (ADR 0019).

A request without a session is 401 before anything else is looked at. With the principal
supplied, a malformed request is 400 ``VALIDATION_FAILED`` — never echoing the value — before any
service, query or rate limit runs (the app's database and Redis are placeholders nothing reaches).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.auth.dependencies import current_principal
from app.core.config import Settings
from app.core.tokens import TokenClaims, TokenType
from app.main import create_app
from app.services.auth_service import Principal

BASE = "/api/v1"
SOME_ID = str(uuid.uuid4())
UNTRUSTED = "do-not-echo-me-1234567890"
READS = [
    f"{BASE}/constitution",
    f"{BASE}/constitution/units/{SOME_ID}",
    f"{BASE}/constitution/articles/{SOME_ID}",
    f"{BASE}/constitution/articles/{SOME_ID}/explanation",
    f"{BASE}/constitution/units/{SOME_ID}/explanation",
    f"{BASE}/constitution/search?q=21",
    f"{BASE}/constitution/offline",
    f"{BASE}/bookmarks",
]


def _principal() -> Principal:
    now = int(time.time())
    return Principal(
        TokenClaims(
            sub=uuid.uuid4(), jti=uuid.uuid4(), iat=now, exp=now + 900, type=TokenType.ACCESS
        )
    )


@pytest.fixture
async def anonymous(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
async def signed_in(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.dependency_overrides[current_principal] = _principal
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _validation(response: object) -> None:
    assert response.status_code == 400, response.text  # type: ignore[attr-defined]
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"  # type: ignore[attr-defined]
    assert UNTRUSTED not in response.text  # type: ignore[attr-defined]


@pytest.mark.parametrize("path", READS)
async def test_reads_need_a_session(anonymous: AsyncClient, path: str) -> None:
    response = await anonymous.get(path)
    assert response.status_code == 401


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_bookmark_writes_need_a_session(anonymous: AsyncClient, method: str) -> None:
    response = await anonymous.request(method, f"{BASE}/bookmarks/article/{SOME_ID}")
    assert response.status_code == 401


@pytest.mark.parametrize("path", [p for p in READS if "search" not in p])
async def test_an_unexpected_parameter_is_refused(signed_in: AsyncClient, path: str) -> None:
    _validation(await signed_in.get(path, params={UNTRUSTED: "1"}))


async def test_search_needs_a_bounded_query(signed_in: AsyncClient) -> None:
    _validation(await signed_in.get(f"{BASE}/constitution/search"))
    _validation(await signed_in.get(f"{BASE}/constitution/search", params={"q": ""}))
    _validation(await signed_in.get(f"{BASE}/constitution/search", params={"q": "x" * 101}))
    _validation(
        await signed_in.get(f"{BASE}/constitution/search", params={"q": "21", UNTRUSTED: "1"})
    )


async def test_ids_and_bookmark_types_are_validated(signed_in: AsyncClient) -> None:
    _validation(await signed_in.get(f"{BASE}/constitution/articles/{UNTRUSTED}"))
    _validation(await signed_in.put(f"{BASE}/bookmarks/quiz/{SOME_ID}"))
    _validation(await signed_in.delete(f"{BASE}/bookmarks/article/{UNTRUSTED}"))


async def test_the_routes_are_documented(signed_in: AsyncClient) -> None:
    paths = (await signed_in.get("/openapi.json")).json()["paths"]
    for path in (
        "/api/v1/constitution",
        "/api/v1/constitution/units/{id}",
        "/api/v1/constitution/articles/{id}",
        "/api/v1/constitution/articles/{id}/explanation",
        "/api/v1/constitution/articles/{id}/summary",
        "/api/v1/constitution/search",
        "/api/v1/constitution/offline",
        "/api/v1/bookmarks",
        "/api/v1/bookmarks/{content_type}/{id}",
    ):
        assert path in paths, path
