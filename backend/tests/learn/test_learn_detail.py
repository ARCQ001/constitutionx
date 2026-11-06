"""``GET /api/v1/learn/modules/{id}`` — ADR 0013 ("API contract", A5, A7, P2, P3; addendum
R5), §12 provenance, REQ-CNT-003.

Every §10 field but ``reviewer_id``, the source, and the linked, served Articles in the
Articles list order, reached only through ``(learning_module, explains, article)``.
``RESOURCE_NOT_FOUND`` for any module that is not served, absent or draft alike, so a
draft's existence is never disclosed; a constant statement count whatever the module's
Article count.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select

from app.db.models.content import LearningModule
from app.db.models.enums import ContentType, RelationType
from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn, execute
from tests.learn.conftest import (
    ARTICLE_FIELDS,
    DETAIL_FIELDS,
    MODULES,
    SOURCE_FIELDS,
    UNSERVED,
    Learn,
)

NOT_FOUND = {"code": "RESOURCE_NOT_FOUND", "message": "We couldn't find what you were looking for."}


async def _get(client: AsyncClient, user: SignedIn, module_id: uuid.UUID | str) -> Response:
    return await client.get(f"{MODULES}/{module_id}", headers=auth(user))


def _numbers(response: Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [article["number"] for article in response.json()["data"]["articles"]]


def _not_found(response: Response) -> dict[str, Any]:
    """The 404 envelope, without the per-request id."""
    assert response.status_code == 404
    assert response.headers["Cache-Control"] == "no-store"
    error: dict[str, Any] = response.json()["error"]
    assert {key: error[key] for key in NOT_FOUND} == NOT_FOUND
    assert error["details"] == []
    assert "Fixture" not in response.text
    return {key: value for key, value in error.items() if key != "request_id"}


# ------------------------------------------------------------------ success


async def test_the_detail_is_every_field_but_the_reviewer_with_source_and_articles(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """Module 7 of the committed structure: 31A, 31B and 31C; 31D is not linked."""
    modules, articles = await learn.committed()
    (row,) = await execute(
        learn.database, select(LearningModule.__table__).where(LearningModule.id == modules[7])
    )

    response = await _get(client, reader, modules[7])

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    data = response.json()["data"]
    assert set(data) == DETAIL_FIELDS
    assert "reviewer_id" not in data
    assert str(reader.user_id) not in response.text  # the reviewer's account never shows
    assert data == {
        "id": str(modules[7]),
        "title": "Fixture module 7",
        "topic": "Fixture topic",
        "order_index": 7,
        "objective": None,
        "body": None,
        "verification_status": "verified",
        "reviewed_at": "2026-10-02T12:30:45Z",
        "source_id": str(learn.source_id),
        "created_at": row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at": row["updated_at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "id": str(learn.source_id),
            "authority": "Fixture authority",
            "document": data["source"]["document"],
            "source_type": "constitution",
            "version": "fixture-version-1",
            "effective_date": "2026-05-01",
        },
        "articles": [
            {
                "id": str(articles[number]),
                "number": number,
                "part": "III",
                "chapter": None,
                "title": f"Fixture title {number}",
            }
            for number in ("31A", "31B", "31C")
        ],
    }
    assert set(data["source"]) == SOURCE_FIELDS
    assert all(set(article) == ARTICLE_FIELDS for article in data["articles"])
    assert "official_text" not in response.text and "Fixture text" not in response.text
    assert str(articles["31D"]) not in response.text


async def test_stored_objective_and_body_are_returned_as_stored(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(1, objective="Fixture objective.", body="Fixture body.")

    data = (await _get(client, reader, module_id)).json()["data"]

    assert (data["objective"], data["body"], data["articles"]) == (
        "Fixture objective.",
        "Fixture body.",
        [],
    )


async def test_articles_are_in_the_articles_list_order(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(3)
    for number in ("22", "21A", "100", "21", "9", "31B", "31A"):
        await learn.link(module_id, await learn.articles.article(number))

    assert _numbers(await _get(client, reader, module_id)) == [
        "9",
        "21",
        "21A",
        "22",
        "31A",
        "31B",
        "100",
    ]


# --------------------------------------------------------- served Articles only


async def test_only_served_articles_linked_by_explains_are_returned(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(3)
    other = await learn.module(4)
    article = learn.articles.article
    await learn.link(module_id, await article("19"))  # the one that is returned
    for number, status in zip(("12", "13", "14", "15", "16"), UNSERVED, strict=True):
        await learn.link(module_id, await article(number, status=status))
    await learn.link(module_id, await article("20", superseded_by_id=uuid.uuid4()))
    related = await article("21")
    for relation_type in RelationType:
        if relation_type is not RelationType.EXPLAINS:
            await learn.link(module_id, related, relation_type=relation_type)
    await learn.link(module_id, await article("21A"), reverse=True)
    await learn.link(module_id, await article("22"), to_type=ContentType.CONCEPT)
    await learn.link(other, await article("23"))  # another module's Article
    await learn.link(module_id, uuid.uuid4())  # dangling: no such Article

    assert _numbers(await _get(client, reader, module_id)) == ["19"]


# ----------------------------------------------------------------- not found


async def test_absent_and_unserved_modules_are_the_same_404(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    absent = _not_found(await _get(client, reader, uuid.uuid4()))

    for order, status in enumerate(UNSERVED, start=1):
        module_id = await learn.module(order, status=status)
        await learn.link(module_id, await learn.articles.article(str(order + 11)))
        assert _not_found(await _get(client, reader, module_id)) == absent


@pytest.mark.parametrize(
    "module_id", ["not-a-uuid", "12345", "x" * 300], ids=["text", "digits", "long"]
)
async def test_a_malformed_id_is_400_and_never_echoed(
    client: AsyncClient, learn: Learn, reader: SignedIn, module_id: str
) -> None:
    response = await _get(client, reader, module_id)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["details"] == [{"field": "id", "issue": "is not valid"}]
    assert module_id not in response.text
    assert response.headers["Cache-Control"] == "no-store"


async def test_the_detail_takes_no_query_parameter_and_ignores_one(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """The detail declares no query parameter; the contract's 400 for unknown parameters
    is the list's, and an extra one on the detail changes nothing."""
    module_id = await learn.module(1)

    response = await client.get(
        f"{MODULES}/{module_id}", params={"page": "1"}, headers=auth(reader)
    )

    assert response.status_code == 200  # the Articles detail behaves the same way


async def test_without_a_session_even_a_malformed_id_is_401(
    client: AsyncClient, learn: Learn
) -> None:
    module_id = await learn.module(1)

    for path in (f"{MODULES}/{module_id}", f"{MODULES}/not-a-uuid"):
        response = await client.get(path)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert "Fixture" not in response.text


# --------------------------------------------------------- statement count


async def test_a_detail_costs_the_same_statements_whatever_its_article_count(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    empty = await learn.module(1)
    full = await learn.module(2)
    for number in range(12, 42):
        await learn.link(full, await learn.articles.article(str(number)))

    with statements(app) as none:
        assert _numbers(await _get(client, reader, empty)) == []
    with statements(app) as thirty:
        assert len(_numbers(await _get(client, reader, full))) == 30

    # The session's user, the module joined to its source, then its Articles.
    assert len(none) == len(thirty) == 3
    assert "content_source" in thirty[1]
    assert "content_relation" in thirty[2] and "official_text" not in thirty[2]
