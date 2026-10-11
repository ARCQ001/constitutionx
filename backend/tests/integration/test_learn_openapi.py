"""The Learn routes in the OpenAPI document — ADR 0013 ("API contract"); Phase 2
evidence, observation 6 (no advertised 422).

No database: the document is built from the routes and the response models.
"""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

LIST = "/api/v1/learn/modules"
DETAIL = "/api/v1/learn/modules/{id}"
LIST_STATUSES = {"200", "400", "401", "429", "503", "default"}


async def _document(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


async def test_list_and_detail_are_documented_with_400_and_no_422(client: AsyncClient) -> None:
    paths = (await _document(client))["paths"]

    assert set(paths[LIST]["get"]["responses"]) == LIST_STATUSES
    assert set(paths[DETAIL]["get"]["responses"]) == LIST_STATUSES | {"404"}


async def test_the_list_documents_only_page_and_page_size(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][LIST]["get"]

    params = {p["name"]: p for p in operation["parameters"] if p["in"] == "query"}

    assert set(params) == {"page", "page_size"}
    assert (params["page"]["schema"]["minimum"], params["page"]["schema"]["default"]) == (1, 1)
    size = params["page_size"]["schema"]
    assert (size["minimum"], size["maximum"], size["default"]) == (1, 100, 20)


async def test_the_detail_takes_its_id_as_a_uuid(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][DETAIL]["get"]

    (param,) = [p for p in operation["parameters"] if p["in"] == "path"]

    assert param["name"] == "id"
    assert param["schema"]["format"] == "uuid"


async def test_the_response_models_carry_exactly_the_contract_fields(client: AsyncClient) -> None:
    schemas = (await _document(client))["components"]["schemas"]

    assert set(schemas["LearnModuleListItem"]["properties"]) == {
        "id",
        "title",
        "topic",
        "order_index",
        "article_count",
        "verification_status",
        "reviewed_at",
        "source_id",
    }
    assert set(schemas["LearnModuleDetail"]["properties"]) == {
        "id",
        "title",
        "topic",
        "order_index",
        "objective",
        "body",
        "verification_status",
        "reviewed_at",
        "source_id",
        "created_at",
        "updated_at",
        "source",
        "articles",
    }
    assert set(schemas["LearnModuleArticle"]["properties"]) == {
        "id",
        "number",
        "part",
        "chapter",
        "title",
    }
    for name in ("LearnModuleListItem", "LearnModuleDetail", "LearnModuleArticle"):
        assert "reviewer_id" not in schemas[name]["properties"]
