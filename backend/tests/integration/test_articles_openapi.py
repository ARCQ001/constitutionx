"""The Articles routes in the OpenAPI document — §9.7, §9.8; Phase 2 evidence,
observation 6 (no advertised 422); REQ-ENV-003 (development only).
"""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

LIST = "/api/v1/articles"
DETAIL = "/api/v1/articles/{id}"


async def _document(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


async def test_both_routes_are_documented_with_400_and_no_422(client: AsyncClient) -> None:
    paths = (await _document(client))["paths"]

    for path, statuses in (
        (LIST, {"200", "400", "401", "429", "503", "default"}),
        (DETAIL, {"200", "400", "401", "404", "429", "503", "default"}),
    ):
        responses = paths[path]["get"]["responses"]
        assert set(responses) == statuses
        assert "422" not in responses


async def test_the_list_documents_exactly_its_allow_listed_parameters(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][LIST]["get"]

    params = {p["name"]: p for p in operation["parameters"] if p["in"] == "query"}

    assert set(params) == {"page", "page_size", "part", "number", "sort"}
    assert params["sort"]["schema"]["enum"] == ["number", "-number"]
    assert params["sort"]["schema"]["default"] == "number"


async def test_the_detail_takes_its_id_as_a_uuid(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][DETAIL]["get"]

    (param,) = [p for p in operation["parameters"] if p["in"] == "path"]

    assert param["name"] == "id"
    assert param["schema"]["format"] == "uuid"
