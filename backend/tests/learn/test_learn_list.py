"""``GET /api/v1/learn/modules`` — ADR 0013 ("API contract"), §9.4 (REQ-API-006/007/008),
REQ-CNT-003, REQ-SEC-011, REQ-PERF-004.

Authentication first, verified modules only, the list projection with ``article_count``
over linked, served Articles, the order, pagination bounds, ``page`` and ``page_size``
as the only parameters, validation that never echoes a value, a constant statement
count whatever the page size, and a crash that is a 500 with no stack trace.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response

from app.api.v1.learn.dependencies import get_learn_service
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn
from tests.learn.conftest import COMMITTED_LINKS, LIST_FIELDS, MODULES, UNSERVED, Learn

RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")


async def _list(client: AsyncClient, user: SignedIn, **params: Any) -> Response:
    return await client.get(MODULES, params=params, headers=auth(user))


def _orders(response: Response) -> list[int | None]:
    assert response.status_code == 200, response.text
    return [item["order_index"] for item in response.json()["data"]]


def _validation(response: Response) -> list[dict[str, str]]:
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    details: list[dict[str, str]] = error["details"]
    return details


# ------------------------------------------------------------ authentication


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-token"}, {"Authorization": "Basic abc"}],
    ids=["missing", "invalid", "wrong-scheme"],
)
async def test_a_request_without_a_valid_session_is_401(
    client: AsyncClient, learn: Learn, headers: dict[str, str]
) -> None:
    await learn.module(1)

    response = await client.get(MODULES, params={"page_size": "0"}, headers=headers)

    assert response.status_code == 401  # before validation: a bad query does not matter
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"
    assert response.headers["Cache-Control"] == "no-store"
    assert "Fixture" not in response.text


# ------------------------------------------------------- envelope and fields


async def test_a_page_is_the_list_projection_in_the_envelope(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(2, objective="Fixture objective.", body="Fixture body.")
    for number in ("14", "15"):
        await learn.link(module_id, await learn.articles.article(number))

    response = await _list(client, reader)

    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {"page": 1, "page_size": 20, "total": 1, "has_next": False}
    (item,) = body["data"]
    assert set(item) == LIST_FIELDS  # no objective, body or reviewer_id (REQ-API-008)
    assert item == {
        "id": str(module_id),
        "title": "Fixture module 2",
        "topic": "Fixture topic",
        "order_index": 2,
        "article_count": 2,
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(learn.source_id),
    }
    assert "Fixture objective" not in response.text and "Fixture body" not in response.text
    assert str(reader.user_id) not in response.text  # the reviewer's account never shows
    assert response.headers["Cache-Control"] == "no-store"  # REQ-SEC-011


async def test_the_committed_structure_lists_eight_modules_and_their_counts(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """Module 7 counts 31A, 31B and 31C: 31D exists as an Article but is not linked."""
    await learn.committed()

    response = await _list(client, reader)

    assert _orders(response) == list(range(1, 9))
    counts = [item["article_count"] for item in response.json()["data"]]
    assert counts == [len(COMMITTED_LINKS[order]) for order in range(1, 9)]
    assert counts == [2, 5, 5, 2, 4, 2, 3, 4] and sum(counts) == 27


async def test_only_verified_modules_are_served(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await learn.module(1)
    for order, status in enumerate(UNSERVED, start=2):
        await learn.module(order, status=status)

    response = await _list(client, reader)

    assert _orders(response) == [1]
    assert response.json()["meta"]["total"] == 1


async def test_no_served_module_is_an_empty_page(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await learn.module(1, status=VerificationStatus.DRAFT)

    response = await _list(client, reader)

    assert response.status_code == 200
    assert response.json() == {
        "data": [],
        "meta": {"page": 1, "page_size": 20, "total": 0, "has_next": False},
    }


# ------------------------------------------------------------- article_count


async def test_article_count_counts_only_served_articles_linked_by_explains(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(3)
    article = learn.articles.article
    await learn.link(module_id, await article("19"))  # counted
    await learn.link(module_id, await article("20", status=VerificationStatus.DRAFT))
    await learn.link(module_id, await article("21", superseded_by_id=uuid.uuid4()))
    await learn.link(module_id, await article("21A"), relation_type=RelationType.RELATED)
    await learn.link(module_id, await article("22"), reverse=True)
    await learn.link(module_id, await article("23"), to_type=ContentType.CONCEPT)
    await learn.link(module_id, uuid.uuid4())  # dangling: no such Article

    (item,) = (await _list(client, reader)).json()["data"]

    assert item["article_count"] == 1


async def test_a_module_with_no_served_article_counts_zero(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await learn.module(4)

    (item,) = (await _list(client, reader)).json()["data"]

    assert item["article_count"] == 0


# ---------------------------------------------------------------- pagination


async def test_pages_are_bounded_and_say_whether_more_follow(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    for order in range(1, 6):
        await learn.module(order)

    first = await _list(client, reader, page=1, page_size=2)
    last = await _list(client, reader, page=3, page_size=2)
    beyond = await _list(client, reader, page=4, page_size=2)

    assert _orders(first) == [1, 2]
    assert first.json()["meta"] == {"page": 1, "page_size": 2, "total": 5, "has_next": True}
    assert _orders(last) == [5]
    assert last.json()["meta"]["has_next"] is False
    assert _orders(beyond) == []
    assert beyond.json()["meta"] == {"page": 4, "page_size": 2, "total": 5, "has_next": False}


@pytest.mark.parametrize(
    ("params", "field", "issue"),
    [
        ({"page": "0"}, "page", "must be ≥ 1"),
        ({"page_size": "0"}, "page_size", "must be ≥ 1"),
        ({"page_size": "101"}, "page_size", "must be ≤ 100"),
        ({"page": "two"}, "page", "must be a whole number"),
    ],
    ids=["page-0", "size-0", "size-101", "page-text"],
)
async def test_out_of_range_paging_is_400_and_never_echoed(
    client: AsyncClient,
    learn: Learn,
    reader: SignedIn,
    params: dict[str, str],
    field: str,
    issue: str,
) -> None:
    response = await _list(client, reader, **params)

    assert _validation(response) == [{"field": field, "issue": issue}]
    assert "two" not in response.text
    assert response.headers["Cache-Control"] == "no-store"


async def test_the_largest_page_is_100(client: AsyncClient, learn: Learn, reader: SignedIn) -> None:
    response = await _list(client, reader, page_size=100)

    assert response.status_code == 200
    assert response.json()["meta"]["page_size"] == 100


# ------------------------------------------------------------------ ordering


async def test_modules_are_in_order_index_order_ties_on_id(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    for order in (8, 3, 1, 5):
        await learn.module(order)
    tied = sorted([await learn.module(2), await learn.module(2)])

    response = await _list(client, reader)

    assert _orders(response) == [1, 2, 2, 3, 5, 8]
    data = response.json()["data"]
    assert [uuid.UUID(item["id"]) for item in data[1:3]] == tied


# ---------------------------------------------------------------- parameters


@pytest.mark.parametrize("name", ["sort", "topic", "order_index", "x<script>"])
async def test_any_parameter_but_paging_is_400_named_by_location_only(
    client: AsyncClient, learn: Learn, reader: SignedIn, name: str
) -> None:
    response = await _list(client, reader, **{name: "order_index"})

    assert _validation(response) == [
        {"field": "query", "issue": "contains a field that isn't allowed"}
    ]
    assert name not in response.text
    assert "order_index" not in response.text


async def test_a_repeated_parameter_is_400(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    response = await client.get(f"{MODULES}?page=1&page=2", headers=auth(reader))

    assert _validation(response) == [{"field": "page", "issue": "must be given only once"}]


async def test_a_400_is_not_counted_against_the_limit(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    refused = await _list(client, reader, sort="title")
    counted = await _list(client, reader)

    assert refused.status_code == 400
    for header in RATE_LIMIT_HEADERS:
        assert header not in refused.headers
    assert counted.headers["X-RateLimit-Remaining"] == "299"  # the first counted request


# --------------------------------------------------------- statement count


async def test_a_page_costs_the_same_statements_whatever_its_size(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await learn.committed()

    with statements(app) as one:
        assert len(_orders(await _list(client, reader, page_size=1))) == 1
    with statements(app) as eight:
        assert len(_orders(await _list(client, reader, page_size=8))) == 8

    # The session's user, then the count and the page (REQ-PERF-004: no N+1).
    assert len(one) == len(eight) == 3
    page_query = eight[-1]
    assert "content_relation" in page_query  # article_count in the same statement
    assert "objective" not in page_query and "official_text" not in page_query


# ------------------------------------------------------------- crash (500)


@pytest.mark.parametrize("path_suffix", ["", "/00000000-0000-4000-8000-000000000000"])
async def test_a_crash_is_500_with_no_stack_trace(
    app: FastAPI, client: AsyncClient, reader: SignedIn, path_suffix: str
) -> None:
    def explode() -> None:
        raise RuntimeError("internal detail: /srv/app/learn.py line 1")

    app.dependency_overrides[get_learn_service] = explode
    try:
        response = await client.get(f"{MODULES}{path_suffix}", headers=auth(reader))
    finally:
        app.dependency_overrides.pop(get_learn_service, None)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert response.json()["error"]["details"] == []
    assert response.headers["Cache-Control"] == "no-store"
    for leak in ("Traceback", "RuntimeError", "internal detail", "learn.py"):
        assert leak not in response.text
