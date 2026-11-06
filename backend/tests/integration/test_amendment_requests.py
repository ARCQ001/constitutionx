"""Amendment Act request boundaries — no database, no Redis (migration 0014, proposed).

A request without a session is 401 before anything else is looked at. With the principal
supplied, a malformed request is 400 ``VALIDATION_FAILED`` — never echoing the value — before any
service, query or rate limit runs.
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
from app.services.amendment_service import act_number
from app.services.auth_service import Principal

BASE = "/api/v1"
SOME_ID = str(uuid.uuid4())
UNTRUSTED = "do-not-echo-me-1234567890"
READS = [
    f"{BASE}/amendment-acts",
    f"{BASE}/amendment-acts/{SOME_ID}",
    f"{BASE}/amendment-acts/search?q=44",
    f"{BASE}/amendment-acts/offline",
    f"{BASE}/amendment-acts/bookmarks",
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
    assert (await anonymous.get(path)).status_code == 401


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_bookmark_writes_need_a_session(anonymous: AsyncClient, method: str) -> None:
    response = await anonymous.request(method, f"{BASE}/amendment-acts/{SOME_ID}/bookmark")
    assert response.status_code == 401


@pytest.mark.parametrize("path", [p for p in READS if "search" not in p])
async def test_an_unexpected_parameter_is_refused(signed_in: AsyncClient, path: str) -> None:
    _validation(await signed_in.get(path, params={UNTRUSTED: "1"}))


async def test_search_needs_a_bounded_query(signed_in: AsyncClient) -> None:
    _validation(await signed_in.get(f"{BASE}/amendment-acts/search"))
    _validation(await signed_in.get(f"{BASE}/amendment-acts/search", params={"q": ""}))
    _validation(await signed_in.get(f"{BASE}/amendment-acts/search", params={"q": "x" * 101}))


async def test_an_act_id_must_be_a_uuid(signed_in: AsyncClient) -> None:
    _validation(await signed_in.get(f"{BASE}/amendment-acts/{UNTRUSTED}"))


@pytest.mark.parametrize(
    ("query", "number"),
    [
        ("44", 44),
        ("44th", 44),
        ("44th amendment", 44),
        ("Act 101", 101),
        ("1st", 1),
        ("article 21", None),
        ("forty", None),
        ("", None),
    ],
)
def test_an_act_number_is_read_from_the_query(query: str, number: int | None) -> None:
    assert act_number(query) == number
