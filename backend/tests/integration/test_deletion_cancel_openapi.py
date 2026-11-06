"""``POST /auth/deletion/cancel`` in the OpenAPI document — §47.1; ADR 0011 (K1).

No database: the document is built from the routes and models alone. Like every
other auth route, it is documented through the auth router's own ``_errors``,
which adds no ``default`` response, so FastAPI also lists a 422 the route never
returns (validation is 400). That is the auth routes' existing convention, kept
here as it is.
"""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

PATH = "/api/v1/auth/deletion/cancel"


async def _document(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


async def test_it_is_a_post_documenting_its_refusals_as_login_does(client: AsyncClient) -> None:
    paths = (await _document(client))["paths"]
    operation = paths[PATH]
    login = set(paths["/api/v1/auth/login"]["post"]["responses"])

    assert set(operation) == {"post"}
    statuses = set(operation["post"]["responses"])
    assert statuses == {"200", "400", "401", "403", "409", "429", "503", "422"}
    assert statuses == login | {"409"}  # login's set, plus "already active"


async def test_it_takes_exactly_the_sign_in_credentials(client: AsyncClient) -> None:
    document = await _document(client)
    body = document["paths"][PATH]["post"]["requestBody"]["content"]["application/json"]
    name = body["schema"]["$ref"].rsplit("/", 1)[-1]

    schema = document["components"]["schemas"][name]
    assert name == "CancelDeletionRequest"
    assert set(schema["properties"]) == {"email", "password"}
    assert set(schema["required"]) == {"email", "password"}
    assert schema.get("additionalProperties") is False


async def test_it_answers_with_a_token_pair(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][PATH]["post"]
    content = operation["responses"]["200"]["content"]["application/json"]

    assert content["schema"]["$ref"].endswith("Envelope_TokenPair_")


async def test_a_malformed_body_is_400_before_any_limit_or_lookup(client: AsyncClient) -> None:
    """Validation runs first, so this needs no database or Redis."""
    response = await client.post(PATH, json={"email": "reader@example.test"})

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert "X-RateLimit-Limit" not in response.headers


async def test_an_unknown_field_is_refused_and_never_echoed(client: AsyncClient) -> None:
    response = await client.post(
        PATH,
        json={"email": "reader@example.test", "password": "pw", "status": "active-marker"},
    )

    assert response.status_code == 400
    assert "active-marker" not in response.text
    assert "pw" not in response.json()["error"]["message"]
