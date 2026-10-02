"""``GET /api/v1/{cases,institutions,concepts}`` — §9.4, §9.8 (REQ-API-006/007/008,
REQ-API-013), REQ-CNT-003, REQ-SEC-011, REQ-PERF-004; ADR 0012 (A6, OA8).

Each test runs once per resource. Authentication, the honest empty page Phase 5
serves, served rows only, the list projection, pagination bounds, the
allow-listed sorts, validation that never echoes a value, and a constant
statement count. The Cases-only ``year`` filter and sorts are in
``test_cases_year.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response

from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn
from tests.content_reads.conftest import UNSERVED, Content, Resource

RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")


async def _list(client: AsyncClient, resource: Resource, user: SignedIn, **params: Any) -> Response:
    return await client.get(resource.path, params=params, headers=auth(user))


def _names(response: Response) -> list[str | None]:
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["data"]]


def _validation(response: Response) -> list[dict[str, str]]:
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    details: list[dict[str, str]] = error["details"]
    return details


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-token"}, {"Authorization": "Basic abc"}],
    ids=["missing", "invalid", "wrong-scheme"],
)
async def test_a_request_without_a_valid_session_is_401(
    client: AsyncClient, content: Content, resource: Resource, headers: dict[str, str]
) -> None:
    await content.add(resource, "Fixture A")

    response = await client.get(resource.path, params={"page_size": "0"}, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"
    assert "Fixture" not in response.text


async def test_with_no_content_the_page_is_honestly_empty(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    """Phase 5 ships no rows for these resources (OA8): nothing is invented."""
    response = await _list(client, resource, reader)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "data": [],
        "meta": {"page": 1, "page_size": 20, "total": 0, "has_next": False},
    }


async def test_only_verified_rows_are_served_as_the_list_projection(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    year: dict[str, Any] = {"year": 1999} if resource.name == "cases" else {}
    served = await content.add(resource, "Fixture A", **year)
    for status in UNSERVED:
        await content.add(resource, f"Fixture {status.value}", status=status)

    response = await _list(client, resource, reader)

    body = response.json()
    assert body["meta"] == {"page": 1, "page_size": 20, "total": 1, "has_next": False}
    (item,) = body["data"]
    assert set(item) == resource.list_fields  # heavy fields stay on the detail
    expected = {
        "id": str(served),
        "name": "Fixture A",
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(content.source_id),
    }
    assert item == expected | year


async def test_pages_are_bounded_and_say_whether_more_follow(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    for letter in "ABCDE":
        await content.add(resource, f"Fixture {letter}")

    first = await _list(client, resource, reader, page=1, page_size=2)
    last = await _list(client, resource, reader, page=3, page_size=2)
    beyond = await _list(client, resource, reader, page=4, page_size=2)
    widest = await _list(client, resource, reader, page_size=100)

    assert _names(first) == ["Fixture A", "Fixture B"]
    assert first.json()["meta"] == {"page": 1, "page_size": 2, "total": 5, "has_next": True}
    assert _names(last) == ["Fixture E"]
    assert last.json()["meta"]["has_next"] is False
    assert _names(beyond) == []
    assert widest.json()["meta"]["page_size"] == 100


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
async def test_out_of_range_paging_is_400(
    client: AsyncClient,
    content: Content,
    resource: Resource,
    reader: SignedIn,
    params: dict[str, str],
    field: str,
    issue: str,
) -> None:
    response = await _list(client, resource, reader, **params)

    assert _validation(response) == [{"field": field, "issue": issue}]


async def test_name_order_either_way_unnamed_last_ties_on_id(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    for name in ("Fixture C", None, "Fixture A", "Fixture B"):
        await content.add(resource, name)
    twins = sorted(
        [await content.add(resource, "Fixture T"), await content.add(resource, "Fixture T")]
    )

    ascending = await _list(client, resource, reader)
    explicit = await _list(client, resource, reader, sort="name")
    descending = await _list(client, resource, reader, sort="-name")

    names = ["Fixture A", "Fixture B", "Fixture C", "Fixture T", "Fixture T", None]
    assert _names(ascending) == names
    assert _names(explicit) == names
    assert _names(descending) == [
        "Fixture T",
        "Fixture T",
        "Fixture C",
        "Fixture B",
        "Fixture A",
        None,
    ]
    for response in (ascending, descending):
        tied = [item["id"] for item in response.json()["data"] if item["name"] == "Fixture T"]
        assert tied == [str(twin) for twin in twins]


@pytest.mark.parametrize(
    "params",
    [{"sort": "title"}, {"sort": "-id"}, {"sort": ""}, {"sort": "name' OR '1'='1"}],
    ids=["unknown", "id", "empty", "injection"],
)
async def test_a_sort_outside_the_allow_list_is_400_and_never_echoed(
    client: AsyncClient,
    content: Content,
    resource: Resource,
    reader: SignedIn,
    params: dict[str, str],
) -> None:
    response = await _list(client, resource, reader, **params)

    assert _validation(response) == [{"field": "sort", "issue": "is not valid"}]
    if params["sort"]:
        assert params["sort"] not in response.text


async def test_an_unknown_parameter_is_400_named_by_location_only(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    response = await _list(client, resource, reader, part="III", **{"x<script>": "1"})

    assert _validation(response) == [
        {"field": "query", "issue": "contains a field that isn't allowed"}
    ]
    assert "<script>" not in response.text


async def test_a_filter_the_resource_lacks_is_an_unknown_parameter(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    """``number`` belongs to Articles, ``year`` to Cases alone."""
    for name in ("number", "year"):
        if name == "year" and resource.name == "cases":
            continue
        response = await _list(client, resource, reader, **{name: "1"})
        assert _validation(response) == [
            {"field": "query", "issue": "contains a field that isn't allowed"}
        ]


async def test_a_repeated_parameter_is_400(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    response = await client.get(
        f"{resource.path}?sort=name&sort=-name&page=1&page=2", headers=auth(reader)
    )

    assert _validation(response) == [
        {"field": "page", "issue": "must be given only once"},
        {"field": "sort", "issue": "must be given only once"},
    ]


async def test_a_400_is_not_counted_against_the_limit(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    refused = await _list(client, resource, reader, sort="title")
    counted = await _list(client, resource, reader)

    assert refused.status_code == 400
    for header in RATE_LIMIT_HEADERS:
        assert header not in refused.headers
    assert counted.headers["X-RateLimit-Remaining"] == "299"


async def test_a_page_costs_the_same_statements_whatever_its_size(
    app: FastAPI, client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    for n in range(30):
        await content.add(resource, f"Fixture {n:02d}")

    with statements(app) as one:
        assert len(_names(await _list(client, resource, reader, page_size=1))) == 1
    with statements(app) as thirty:
        assert len(_names(await _list(client, resource, reader, page_size=30))) == 30

    assert len(one) == len(thirty) == 3  # the session's user, the count, the page
    page_query = thirty[-1]
    for heavy in set(resource.detail_only):
        assert heavy not in page_query  # REQ-API-008: list columns only
