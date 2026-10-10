"""``GET /api/v1/{cases,institutions,concepts}/{id}`` — §9.8 (REQ-API-013), §12
provenance, REQ-CNT-003, §34; ADR 0012.

Each test runs once per resource: every §10 field but ``reviewer_id``, the
source it was taken from, and the resource's ``*_NOT_FOUND`` for anything not
served — absent or unverified alike.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select

from app.db.models.enums import VerificationStatus
from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn, execute
from tests.content_reads.conftest import SOURCE_FIELDS, UNSERVED, Content, Resource

MESSAGE = "We couldn't find what you were looking for."


async def _get(
    client: AsyncClient, resource: Resource, user: SignedIn, row_id: uuid.UUID | str
) -> Response:
    return await client.get(f"{resource.path}/{row_id}", headers=auth(user))


def _assert_not_found(response: Response, resource: Resource) -> None:
    assert response.status_code == 404
    error = response.json()["error"]
    assert (error["code"], error["message"], error["details"]) == (resource.not_found, MESSAGE, [])
    assert "Fixture" not in response.text


async def test_the_detail_is_every_field_but_the_reviewer_with_its_source(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    year: dict[str, Any] = {"year": 1999} if resource.name == "cases" else {}
    row_id = await content.add(resource, "Fixture A", **year)
    table = resource.model.__table__
    (row,) = await execute(content.database, select(table).where(table.c.id == row_id))

    response = await _get(client, resource, reader, row_id)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    data = response.json()["data"]
    assert set(data) == resource.detail_fields
    assert "reviewer_id" not in data
    assert str(reader.user_id) not in response.text  # the reviewer's account never shows
    assert data == {
        "id": str(row_id),
        "name": "Fixture A",
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(content.source_id),
        **year,
        **resource.detail_json,
        "created_at": row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at": row["updated_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "id": str(content.source_id),
            "authority": "Fixture authority",
            "document": data["source"]["document"],
            "source_type": "constitution",
            "version": "fixture-version-1",
            "effective_date": "2026-05-01",
        },
    }
    assert set(data["source"]) == SOURCE_FIELDS


async def test_an_absent_row_is_not_found(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    _assert_not_found(await _get(client, resource, reader, uuid.uuid4()), resource)


@pytest.mark.parametrize("status", UNSERVED, ids=[status.value for status in UNSERVED])
async def test_an_unverified_row_is_not_found_like_an_absent_one(
    client: AsyncClient,
    content: Content,
    resource: Resource,
    reader: SignedIn,
    status: VerificationStatus,
) -> None:
    row_id = await content.add(resource, "Fixture A", status=status)

    _assert_not_found(await _get(client, resource, reader, row_id), resource)


@pytest.mark.parametrize(
    "row_id", ["not-a-uuid", "12345", "x" * 300], ids=["text", "digits", "long"]
)
async def test_a_malformed_id_is_400_and_never_echoed(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn, row_id: str
) -> None:
    response = await _get(client, resource, reader, row_id)

    assert response.status_code == 400
    error = response.json()["error"]
    assert (error["code"], error["details"]) == (
        "VALIDATION_FAILED",
        [{"field": "id", "issue": "is not valid"}],
    )
    assert row_id not in response.text


async def test_without_a_session_even_a_malformed_id_is_401(
    client: AsyncClient, content: Content, resource: Resource
) -> None:
    row_id = await content.add(resource, "Fixture A")

    for path in (f"{resource.path}/{row_id}", f"{resource.path}/not-a-uuid"):
        response = await client.get(path)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert "Fixture" not in response.text


async def test_a_detail_is_one_statement_after_the_session(
    app: FastAPI, client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    row_id = await content.add(resource, "Fixture A")

    with statements(app) as seen:
        assert (await _get(client, resource, reader, row_id)).status_code == 200

    assert len(seen) == 2  # the session's user, then the row joined to its source
    assert "content_source" in seen[-1]
