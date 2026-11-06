"""Fixtures for the Learn module endpoints — ADR 0013 ("API contract").

The app, database, Redis and the signed-in ``reader`` come from the Articles fixtures
(which come from the authentication fixtures). Every row written here is **synthetic**
test data in the test database (REQ-AGT-003): module titles are visibly fixture strings
and Article rows are the Articles fixtures' own. Only the *structure* of the committed
module records is reused, their eight slots and the Article numbers each links (ADR
0013, "Database relations"), so the endpoints are exercised on the shape the real load
produces. Nothing here is a review: rows are written directly as ``verified`` or not.

Each test starts and ends with no ``content_relation``, ``learning_module``,
``article`` or ``content_source`` row, removed before the ``database`` fixture removes
the users they may reference.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, insert

from app.db.models.content import Article, ContentRelation, ContentSource, LearningModule
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_artifact import read_learn_artifact
from tests.articles.conftest import (
    REVIEWED_AT,
    SOURCE_FIELDS,
    Seeded,
    add_source,
    app,
    app_for,
    auth_database_url,
    auth_settings,
    client,
    client_for,
    database,
    reader,
    test_database_url,
)
from tests.auth.conftest import SignedIn, execute

# The shared fixtures, re-exported so this package runs the same app.
__all__ = [
    "SOURCE_FIELDS",
    "app",
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client",
    "client_for",
    "database",
    "reader",
    "test_database_url",
]

MODULES = "/api/v1/learn/modules"
VERIFIED = VerificationStatus.VERIFIED
UNSERVED = (
    VerificationStatus.DRAFT,
    VerificationStatus.IN_REVIEW,
    VerificationStatus.REJECTED,
    VerificationStatus.SUPERSEDED,
    VerificationStatus.RETIRED,
)

#: What a list item carries (ADR 0013): identifying and governance fields only.
LIST_FIELDS = frozenset(
    {
        "id",
        "title",
        "topic",
        "order_index",
        "article_count",
        "verification_status",
        "reviewed_at",
        "source_id",
    }
)
#: What a detail carries: every §10 field but ``reviewer_id``, the source, the Articles.
DETAIL_FIELDS = frozenset(
    {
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
)
#: A linked Article: the Articles list's identifying fields only, no ``official_text``.
ARTICLE_FIELDS = frozenset({"id", "number", "part", "chapter", "title"})

#: The committed records' structure: slot → the Article numbers it links (27 in all).
COMMITTED_LINKS = {m.order_index: m.article_numbers for m in read_learn_artifact().modules}


@dataclass(frozen=True)
class Learn:
    """Writes synthetic modules, relations and Articles; all of them go when a test ends."""

    articles: Seeded

    @property
    def database(self) -> SecretStr:
        return self.articles.database

    @property
    def source_id(self) -> uuid.UUID:
        return self.articles.source_id

    async def module(
        self, order: int | None, *, status: VerificationStatus = VERIFIED, **values: Any
    ) -> uuid.UUID:
        """One synthetic module; ``verified`` rows get a reviewer and a review time."""
        reviewed = status is VERIFIED
        row = {
            "title": f"Fixture module {order}",
            "topic": "Fixture topic",
            "order_index": order,
            "objective": None,
            "body": None,
            "source_id": self.source_id,
            "verification_status": status,
            "reviewer_id": self.articles.reviewer_id if reviewed else None,
            "reviewed_at": REVIEWED_AT if reviewed else None,
            **values,
        }
        rows = await execute(
            self.database, insert(LearningModule).values(**row).returning(LearningModule.id)
        )
        module_id: uuid.UUID = rows[0]["id"]
        return module_id

    async def link(
        self,
        module_id: uuid.UUID,
        article_id: uuid.UUID,
        *,
        relation_type: RelationType = RelationType.EXPLAINS,
        to_type: ContentType = ContentType.ARTICLE,
        reverse: bool = False,
    ) -> None:
        """A relation; by default the one convention that counts (ADR 0013, A7)."""
        ends = {
            "from_type": ContentType.LEARNING_MODULE,
            "from_id": module_id,
            "to_type": to_type,
            "to_id": article_id,
        }
        if reverse:
            ends = {
                "from_type": to_type,
                "from_id": article_id,
                "to_type": ContentType.LEARNING_MODULE,
                "to_id": module_id,
            }
        await execute(
            self.database, insert(ContentRelation).values(**ends, relation_type=relation_type)
        )

    async def committed(self) -> tuple[dict[int, uuid.UUID], dict[str, uuid.UUID]]:
        """The committed structure: 30 Articles, eight verified modules, 27 relations."""
        articles = {number: await self.articles.article(number) for number in EXPECTED_NUMBERS}
        modules: dict[int, uuid.UUID] = {}
        for order, numbers in COMMITTED_LINKS.items():
            modules[order] = await self.module(order)
            for number in numbers:
                await self.link(modules[order], articles[number])
        return modules, articles


async def _clear(database: SecretStr) -> None:
    for model in (ContentRelation, LearningModule, Article, ContentSource):
        await execute(database, delete(model))


@pytest.fixture
async def learn(database: SecretStr, reader: SignedIn) -> AsyncIterator[Learn]:
    await _clear(database)
    source_id = await add_source(database, f"fixture-document-{uuid.uuid4().hex}")
    yield Learn(Seeded(database, source_id, reader.user_id))
    await _clear(database)
