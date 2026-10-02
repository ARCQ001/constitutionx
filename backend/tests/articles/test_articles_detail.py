"""``GET /api/v1/articles/{id}`` — §9.8 (REQ-API-013), §12 provenance,
REQ-CNT-003, §34; ADR 0012.

Every §10 field but ``reviewer_id``, the source it was taken from, and
``ARTICLE_NOT_FOUND`` for anything not served — absent, draft or superseded
alike, so a draft's existence is never disclosed.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select

from app.db.models.content import Article
from app.db.models.enums import VerificationStatus
from app.schemas.jsonb.content import KeyPoint, KeyPoints
from tests.articles.conftest import (
    ARTICLES,
    DETAIL_FIELDS,
    SOURCE_FIELDS,
    Seeded,
    auth,
    statements,
)
from tests.auth.conftest import SignedIn, execute

NOT_FOUND = {"code": "ARTICLE_NOT_FOUND", "message": "We couldn't find what you were looking for."}


async def _get(client: AsyncClient, user: SignedIn, article_id: uuid.UUID | str) -> Response:
    return await client.get(f"{ARTICLES}/{article_id}", headers=auth(user))


def _assert_not_found(response: Response) -> None:
    assert response.status_code == 404
    error = response.json()["error"]
    assert {key: error[key] for key in NOT_FOUND} == NOT_FOUND
    assert error["details"] == []
    assert "Fixture" not in response.text


async def test_the_detail_is_every_field_but_the_reviewer_with_its_source(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    key_points = KeyPoints(points=[KeyPoint(text="Fixture point.", citation_chunk_id=None)])
    article_id = await seeded.article("21A", key_points=key_points)
    (row,) = await execute(
        seeded.database, select(Article.__table__).where(Article.id == article_id)
    )

    response = await _get(client, reader, article_id)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    data = response.json()["data"]
    assert set(data) == DETAIL_FIELDS
    assert "reviewer_id" not in data
    assert str(reader.user_id) not in response.text  # the reviewer's account never shows
    assert data == {
        "id": str(article_id),
        "number": "21A",
        "part": "III",
        "chapter": None,
        "title": "Fixture title 21A",
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(seeded.source_id),
        "official_text": "Fixture text for test number 21A.",
        "simplified_explanation": None,
        "key_points": {"points": [{"text": "Fixture point.", "citation_chunk_id": None}]},
        "supersedes_id": None,
        "superseded_by_id": None,
        "created_at": row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at": row["updated_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "id": str(seeded.source_id),
            "authority": "Fixture authority",
            "document": data["source"]["document"],
            "source_type": "constitution",
            "version": "fixture-version-1",
            "effective_date": "2026-05-01",
        },
    }
    assert set(data["source"]) == SOURCE_FIELDS
    assert data["source"]["document"].startswith("fixture-document-")


async def test_a_new_version_names_the_one_it_supersedes(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    older = await seeded.article("14", status=VerificationStatus.SUPERSEDED)
    newer = await seeded.article(
        "14", source_id=await seeded.source("fixture-document-v2"), supersedes_id=older
    )

    response = await _get(client, reader, newer)

    assert response.json()["data"]["supersedes_id"] == str(older)
    _assert_not_found(await _get(client, reader, older))


async def test_an_absent_article_is_not_found(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    _assert_not_found(await _get(client, reader, uuid.uuid4()))


@pytest.mark.parametrize(
    "status",
    [
        VerificationStatus.DRAFT,
        VerificationStatus.IN_REVIEW,
        VerificationStatus.REJECTED,
        VerificationStatus.SUPERSEDED,
        VerificationStatus.RETIRED,
    ],
)
async def test_an_unserved_article_is_not_found_like_an_absent_one(
    client: AsyncClient, seeded: Seeded, reader: SignedIn, status: VerificationStatus
) -> None:
    _assert_not_found(await _get(client, reader, await seeded.article("14", status=status)))


async def test_a_verified_but_superseded_article_is_not_found(
    client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    replaced = await seeded.article("14", superseded_by_id=uuid.uuid4())

    _assert_not_found(await _get(client, reader, replaced))


@pytest.mark.parametrize(
    "article_id", ["not-a-uuid", "12345", "x" * 300], ids=["text", "digits", "long"]
)
async def test_a_malformed_id_is_400_and_never_echoed(
    client: AsyncClient, seeded: Seeded, reader: SignedIn, article_id: str
) -> None:
    response = await _get(client, reader, article_id)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["details"] == [{"field": "id", "issue": "is not valid"}]
    assert article_id not in response.text


async def test_without_a_session_even_a_malformed_id_is_401(
    client: AsyncClient, seeded: Seeded
) -> None:
    article_id = await seeded.article("14")

    for path in (f"{ARTICLES}/{article_id}", f"{ARTICLES}/not-a-uuid"):
        response = await client.get(path)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert "Fixture" not in response.text


async def test_a_detail_is_one_statement_after_the_session(
    app: FastAPI, client: AsyncClient, seeded: Seeded, reader: SignedIn
) -> None:
    article_id = await seeded.article("14")

    with statements(app) as seen:
        assert (await _get(client, reader, article_id)).status_code == 200

    assert len(seen) == 2  # the session's user, then the Article joined to its source
    assert "content_source" in seen[-1]
