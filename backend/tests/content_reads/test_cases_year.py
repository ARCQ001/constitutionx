"""``GET /api/v1/cases`` — the ``year`` filter and sorts (§9.8, REQ-API-006);
ADR 0012. Synthetic rows only (REQ-AGT-003).
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient, Response

from tests.articles.conftest import auth
from tests.auth.conftest import SignedIn
from tests.content_reads.conftest import CASES, Content


async def _list(client: AsyncClient, user: SignedIn, **params: Any) -> Response:
    return await client.get(CASES.path, params=params, headers=auth(user))


def _years(response: Response) -> list[int | None]:
    assert response.status_code == 200, response.text
    return [item["year"] for item in response.json()["data"]]


async def test_the_year_filter_is_exact(
    client: AsyncClient, content: Content, reader: SignedIn
) -> None:
    for name, year in (("Fixture A", 1973), ("Fixture B", 1980), ("Fixture C", 1973)):
        await content.add(CASES, name, year=year)
    await content.add(CASES, "Fixture D", year=None)

    response = await _list(client, reader, year=1973)

    assert [item["name"] for item in response.json()["data"]] == ["Fixture A", "Fixture C"]
    assert response.json()["meta"]["total"] == 2
    assert _years(await _list(client, reader, year=2001)) == []


async def test_year_order_either_way_undated_last(
    client: AsyncClient, content: Content, reader: SignedIn
) -> None:
    for name, year in (("Fixture A", 1980), ("Fixture B", None), ("Fixture C", 1950)):
        await content.add(CASES, name, year=year)

    assert _years(await _list(client, reader, sort="year")) == [1950, 1980, None]
    assert _years(await _list(client, reader, sort="-year")) == [1980, 1950, None]


@pytest.mark.parametrize(
    ("value", "issue"),
    [
        ("nineteen", "must be a whole number"),
        ("1973.5", "must be a whole number"),
        ("", "must be a whole number"),
        (str(2**31), f"must be ≤ {2**31 - 1}"),
        (str(-(2**31) - 1), f"must be ≥ {-(2**31)}"),
    ],
    ids=["text", "decimal", "empty", "too-large", "too-small"],
)
async def test_a_year_that_is_not_a_storable_integer_is_400(
    client: AsyncClient, content: Content, reader: SignedIn, value: str, issue: str
) -> None:
    response = await _list(client, reader, year=value)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["details"] == [{"field": "year", "issue": issue}]
    if value:
        assert value not in response.text
