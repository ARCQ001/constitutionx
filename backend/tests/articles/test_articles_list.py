"""``GET /api/v1/articles`` — §9.4, §9.8 (REQ-API-006/007/008, REQ-API-013),
REQ-CNT-003, REQ-SEC-011, REQ-PERF-004; ADR 0012.

Authentication, served rows only, the list projection, pagination bounds, the
allow-listed filters and sorts, validation that never echoes a value, a
constant statement count whatever the page size, and a crash that is a 500 with no
stack trace.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response

from app.api.v1.articles.dependencies import get_articles_service
from app.db.models.enums import VerificationStatus
from tests.articles.conftest import (
    ARTICLES,
    LIST_FIELDS,
    Seeded,
    auth,
    statements,
)
from tests.auth.conftest import SignedIn

RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")


async def _list(client: AsyncClient, user: SignedIn, **params: Any) -> Response:
    return await client.get(ARTICLES, params=params, headers=auth(user))


def _numbers(response: Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["number"] for item in response.json()["data"]]


def _validation(response: Response) -> list[dict[str, str]]:
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    details: list[dict[str, str]] = error["details"]
    return details


def _echo_surface(response: Response) -> str:
    """The error body as it could echo a value: every field but ``error.request_id``.

    The request id (§9.2) is correlation metadata — a random UUIDv4, or the caller's
    own ``X-Request-ID`` — so a short value can appear in it by chance (CI run
    38290737575: ``21a`` inside ``...12721a17dc5d``). It is checked here to be exactly
    the id the response header carries, then left out; message, details and any
    other field stay in the scan.
    """
    body = response.json()
    error = body["error"]
    assert error["request_id"] == response.headers["X-Request-ID"]
    rest = {key: value for key, value in error.items() if key != "request_id"}
    return json.dumps({**body, "error": rest}, ensure_ascii=False)


# ------------------------------------------------------------ authentication


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-token"}, {"Authorization": "Basic abc"}],
    ids=["missing", "invalid", "wrong-scheme"],
)
async def test_a_request_without_a_valid_session_is_401(
    client: AsyncClient, seeded: Seeded, headers: dict[str, str]
) -> None:
    await seeded.article("14")

    response = await client.get(ARTICLES, params={"page_size": "0"}, headers=headers)

    assert response.status_code == 401  # before validation: a bad query does not matter
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"
    assert "Fixture" not in response.text


# ------------------------------------------------------- envelope and fields


async def test_a_page_is_the_list_projection_in_the_envelope(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    article_id = await seeded.article("14")

    response = await _list(client, reader)

    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {"page": 1, "page_size": 20, "total": 1, "has_next": False}
    (item,) = body["data"]
    assert set(item) == LIST_FIELDS  # no official_text, key_points or explanation
    assert item == {
        "id": str(article_id),
        "number": "14",
        "part": "III",
        "chapter": None,
        "title": "Fixture title 14",
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(seeded.source_id),
    }
    assert response.headers["Cache-Control"] == "no-store"  # REQ-SEC-011


async def test_only_verified_unsuperseded_articles_are_served(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    await seeded.article("14")
    for number, status in [
        ("15", VerificationStatus.DRAFT),
        ("16", VerificationStatus.IN_REVIEW),
        ("17", VerificationStatus.REJECTED),
        ("18", VerificationStatus.SUPERSEDED),
        ("19", VerificationStatus.RETIRED),
    ]:
        await seeded.article(number, status=status)
    await seeded.article("20", superseded_by_id=uuid.uuid4())  # verified, but replaced

    response = await _list(client, reader)

    assert _numbers(response) == ["14"]
    assert response.json()["meta"]["total"] == 1


async def test_no_served_article_is_an_empty_page(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    await seeded.article("14", status=VerificationStatus.DRAFT)

    response = await _list(client, reader)

    assert response.status_code == 200
    assert response.json() == {
        "data": [],
        "meta": {"page": 1, "page_size": 20, "total": 0, "has_next": False},
    }


# ---------------------------------------------------------------- pagination


async def test_pages_are_bounded_and_say_whether_more_follow(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    for number in ("12", "13", "14", "15", "16"):
        await seeded.article(number)

    first = await _list(client, reader, page=1, page_size=2)
    last = await _list(client, reader, page=3, page_size=2)
    beyond = await _list(client, reader, page=4, page_size=2)

    assert _numbers(first) == ["12", "13"]
    assert first.json()["meta"] == {"page": 1, "page_size": 2, "total": 5, "has_next": True}
    assert _numbers(last) == ["16"]
    assert last.json()["meta"]["has_next"] is False
    assert _numbers(beyond) == []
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
async def test_out_of_range_paging_is_400(
    client: AsyncClient,
    seeded: Seeded,
    reader: SignedIn,
    params: dict[str, str],
    field: str,
    issue: str,
) -> None:
    assert _validation(await _list(client, reader, **params)) == [{"field": field, "issue": issue}]


async def test_the_largest_page_is_100(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    response = await _list(client, reader, page_size=100)

    assert response.status_code == 200
    assert response.json()["meta"]["page_size"] == 100


# ------------------------------------------------------------------ ordering


async def test_articles_are_in_number_order_suffixes_after_their_number(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    for number in ("31A", "100", "21A", "9", "22", "21", "31", "12", "31B"):
        await seeded.article(number)
    expected = ["9", "12", "21", "21A", "22", "31", "31A", "31B", "100"]

    ascending = await _list(client, reader)
    explicit = await _list(client, reader, sort="number")
    descending = await _list(client, reader, sort="-number")

    assert _numbers(ascending) == expected
    assert _numbers(explicit) == expected
    assert _numbers(descending) == expected[::-1]


async def test_equal_numbers_break_ties_on_id(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    other = await seeded.source(f"fixture-document-{uuid.uuid4().hex}")
    ids = sorted([await seeded.article("14"), await seeded.article("14", source_id=other)])

    for sort in ("number", "-number"):
        response = await _list(client, reader, sort=sort)
        assert [uuid.UUID(item["id"]) for item in response.json()["data"]] == ids


# ------------------------------------------------------------------- filters


async def test_part_and_number_filter_exactly(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    for number in ("21", "21A", "210"):
        await seeded.article(number)
    await seeded.article("36", part="IV")
    await seeded.article("51A", part="IVA")

    assert _numbers(await _list(client, reader, part="III")) == ["21", "21A", "210"]
    assert _numbers(await _list(client, reader, part="IV")) == ["36"]
    assert _numbers(await _list(client, reader, part="IVA")) == ["51A"]
    assert _numbers(await _list(client, reader, number="21A")) == ["21A"]
    assert _numbers(await _list(client, reader, part="III", number="21")) == ["21"]
    assert _numbers(await _list(client, reader, part="IV", number="21")) == []


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"part": "iii"}, "part"),
        ({"part": "III "}, "part"),
        ({"part": ""}, "part"),
        ({"part": "IIIIIIIII"}, "part"),
        ({"part": "III' OR '1'='1"}, "part"),
        ({"number": "21a"}, "number"),
        ({"number": "1234"}, "number"),
        ({"number": "21ABC"}, "number"),
        ({"number": "21;DROP"}, "number"),
        ({"sort": "title"}, "sort"),
        ({"sort": "-id"}, "sort"),
    ],
    ids=[
        "part-lower",
        "part-space",
        "part-empty",
        "part-long",
        "part-injection",
        "number-lower",
        "number-long",
        "number-suffix",
        "number-injection",
        "sort-unknown",
        "sort-id",
    ],
)
async def test_a_value_outside_the_allow_list_is_400_and_never_echoed(
    client: AsyncClient,
    seeded: Seeded,
    reader: SignedIn,
    params: dict[str, str],
    field: str,
) -> None:
    response = await _list(client, reader, **params)

    (detail,) = _validation(response)
    assert detail["field"] == field
    value = next(iter(params.values()))
    if value.strip():
        assert value not in _echo_surface(response)


async def test_a_request_id_holding_the_rejected_value_is_not_an_echo(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    """The CI collision made deterministic: the caller's id carries ``21a``."""
    response = await client.get(
        ARTICLES,
        params={"number": "21a"},
        headers={**auth(reader), "X-Request-ID": "fixture-21a-request"},
    )

    (detail,) = _validation(response)
    assert detail["field"] == "number"
    assert response.json()["error"]["request_id"] == "fixture-21a-request"
    assert "21a" not in _echo_surface(response)


def _envelope(*, request_id: str, header: str | None = None, message: str, issue: str) -> Response:
    error = {
        "code": "VALIDATION_FAILED",
        "message": message,
        "request_id": request_id,
        "details": [{"field": "number", "issue": issue}],
    }
    headers = {"X-Request-ID": request_id if header is None else header}
    return Response(400, headers=headers, json={"error": error})


def test_the_no_echo_scan_skips_only_the_request_id() -> None:
    """Without a database: the id may hold the value; message and details may not."""
    clean = _envelope(request_id="fixture-21a-request", message="Invalid.", issue="is not valid")
    assert "21a" in clean.text
    assert "21a" not in _echo_surface(clean)

    in_message = _envelope(request_id="fixture-id", message="21a is invalid.", issue="is not valid")
    in_details = _envelope(request_id="fixture-id", message="Invalid.", issue="21a is not valid")
    assert "21a" in _echo_surface(in_message)
    assert "21a" in _echo_surface(in_details)

    mismatched = _envelope(
        request_id="fixture-21a-request", header="another-id", message="Invalid.", issue="x"
    )
    with pytest.raises(AssertionError):
        _echo_surface(mismatched)


async def test_an_unknown_parameter_is_400_named_by_location_only(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    response = await _list(client, reader, chapter="I", **{"x<script>": "1"})

    assert _validation(response) == [
        {"field": "query", "issue": "contains a field that isn't allowed"}
    ]
    assert "<script>" not in response.text
    assert "chapter" not in response.text


async def test_a_repeated_parameter_is_400(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    response = await client.get(f"{ARTICLES}?part=III&part=IV&page=1&page=2", headers=auth(reader))

    assert _validation(response) == [
        {"field": "page", "issue": "must be given only once"},
        {"field": "part", "issue": "must be given only once"},
    ]


async def test_a_400_is_not_counted_against_the_limit(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    refused = await _list(client, reader, sort="title")
    counted = await _list(client, reader)

    assert refused.status_code == 400
    for header in RATE_LIMIT_HEADERS:
        assert header not in refused.headers
    assert counted.headers["X-RateLimit-Remaining"] == "299"  # the first counted request


# --------------------------------------------------------- statement count


async def test_a_page_costs_the_same_statements_whatever_its_size(
    app: FastAPI, client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    for number in range(12, 42):
        await seeded.article(str(number))

    with statements(app) as one:
        assert len(_numbers(await _list(client, reader, page_size=1))) == 1
    with statements(app) as thirty:
        assert len(_numbers(await _list(client, reader, page_size=30))) == 30

    # The session's user, then the count and the page (REQ-PERF-004: no N+1).
    assert len(one) == len(thirty) == 3
    page_query = thirty[-1]
    assert "official_text" not in page_query  # REQ-API-008: list columns only
    assert "key_points" not in page_query


# ------------------------------------------------------------- crash (500)


@pytest.mark.parametrize("path_suffix", ["", "/00000000-0000-4000-8000-000000000000"])
async def test_a_crash_is_500_with_no_stack_trace(
    app: FastAPI, client: AsyncClient, reader: SignedIn, path_suffix: str
) -> None:
    def explode() -> None:
        raise RuntimeError("internal detail: /srv/app/articles.py line 1")

    app.dependency_overrides[get_articles_service] = explode
    try:
        response = await client.get(f"{ARTICLES}{path_suffix}", headers=auth(reader))
    finally:
        app.dependency_overrides.pop(get_articles_service, None)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert response.json()["error"]["details"] == []
    for leak in ("Traceback", "RuntimeError", "internal detail", "articles.py"):
        assert leak not in response.text
