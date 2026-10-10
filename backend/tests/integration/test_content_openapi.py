"""The Cases, Institutions and Concepts routes in the OpenAPI document — §9.7,
§9.8; Phase 2 evidence, observation 6 (no advertised 422).
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

LIST_STATUSES = {"200", "400", "401", "429", "503", "default"}
DETAIL_STATUSES = LIST_STATUSES | {"404"}
QUERY = {
    "cases": ({"page", "page_size", "year", "sort"}, ["name", "-name", "year", "-year"]),
    "institutions": ({"page", "page_size", "sort"}, ["name", "-name"]),
    "concepts": ({"page", "page_size", "sort"}, ["name", "-name"]),
}


async def _paths(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    paths: dict[str, Any] = response.json()["paths"]
    return paths


@pytest.mark.parametrize("name", list(QUERY))
async def test_list_and_detail_are_documented_with_400_and_no_422(
    client: AsyncClient, name: str
) -> None:
    paths = await _paths(client)

    listed = paths[f"/api/v1/{name}"]["get"]["responses"]
    detail = paths[f"/api/v1/{name}/{{id}}"]["get"]["responses"]

    assert set(listed) == LIST_STATUSES
    assert set(detail) == DETAIL_STATUSES


@pytest.mark.parametrize("name", list(QUERY))
async def test_the_list_documents_exactly_its_allow_listed_parameters(
    client: AsyncClient, name: str
) -> None:
    operation = (await _paths(client))[f"/api/v1/{name}"]["get"]
    names, sorts = QUERY[name]

    params = {p["name"]: p for p in operation["parameters"] if p["in"] == "query"}

    assert set(params) == names
    assert params["sort"]["schema"]["enum"] == sorts
    assert params["sort"]["schema"]["default"] == "name"


async def test_the_case_year_is_a_bounded_integer(client: AsyncClient) -> None:
    operation = (await _paths(client))["/api/v1/cases"]["get"]

    (year,) = [p for p in operation["parameters"] if p["name"] == "year"]
    schema = next(s for s in year["schema"]["anyOf"] if s.get("type") == "integer")

    assert (schema["minimum"], schema["maximum"]) == (-(2**31), 2**31 - 1)


@pytest.mark.parametrize("name", list(QUERY))
async def test_the_detail_takes_its_id_as_a_uuid(client: AsyncClient, name: str) -> None:
    operation = (await _paths(client))[f"/api/v1/{name}/{{id}}"]["get"]

    (param,) = [p for p in operation["parameters"] if p["in"] == "path"]

    assert param["name"] == "id"
    assert param["schema"]["format"] == "uuid"
