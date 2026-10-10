"""Fixtures for the Articles Explorer endpoints — §9.8 (REQ-API-013); ADR 0012.

The real application runs over the suite's own test database and Redis
database, through the authentication fixtures (``tests/auth/conftest.py``).
Every Article row here is **synthetic** (REQ-AGT-003, ADR 0012 OA7): the
numbers only exercise the §9.8 number format and ordering, and every text is
visibly a fixture string, never constitutional wording. Each test starts and
ends with no ``article`` or ``content_source`` row, removed before the
``database`` fixture removes the users they may reference.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, event, insert

from app.db.models.content import Article, ContentSource
from app.db.models.enums import SourceType, VerificationStatus
from tests.auth.conftest import (
    SignedIn,
    app,
    app_for,
    auth_database_url,
    auth_settings,
    bearer,
    client,
    client_for,
    database,
    execute,
    sign_in,
    test_database_url,
)

# The authentication fixtures, re-exported so this package runs the same app.
__all__ = [
    "app",
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client",
    "client_for",
    "database",
    "test_database_url",
]

ARTICLES = "/api/v1/articles"
VERIFIED = VerificationStatus.VERIFIED
REVIEWED_AT = datetime(2026, 10, 2, 12, 30, 45, 123456, tzinfo=UTC)

#: What a list item carries (§9.8): identifying and governance fields only.
LIST_FIELDS = frozenset(
    {"id", "number", "part", "chapter", "title", "verification_status", "reviewed_at", "source_id"}
)
#: What a detail adds (§9.8): every other §10 field but ``reviewer_id``, and the source.
DETAIL_FIELDS = LIST_FIELDS | {
    "official_text",
    "simplified_explanation",
    "key_points",
    "supersedes_id",
    "superseded_by_id",
    "created_at",
    "updated_at",
    "source",
}
SOURCE_FIELDS = frozenset(
    {"id", "authority", "document", "source_type", "version", "effective_date"}
)


@dataclass(frozen=True)
class Seeded:
    """The source every seeded Article belongs to, and how to add more."""

    database: SecretStr
    source_id: uuid.UUID
    reviewer_id: uuid.UUID

    async def article(
        self,
        number: str,
        *,
        status: VerificationStatus = VERIFIED,
        part: str | None = "III",
        source_id: uuid.UUID | None = None,
        **values: Any,
    ) -> uuid.UUID:
        """One synthetic Article; ``verified`` rows get a reviewer and a review time."""
        reviewed = status is VERIFIED
        row = {
            "number": number,
            "part": part,
            "chapter": None,
            "title": f"Fixture title {number}",
            "official_text": f"Fixture text for test number {number}.",
            "source_id": source_id or self.source_id,
            "verification_status": status,
            "reviewer_id": self.reviewer_id if reviewed else None,
            "reviewed_at": REVIEWED_AT if reviewed else None,
            **values,
        }
        rows = await execute(self.database, insert(Article).values(**row).returning(Article.id))
        article_id: uuid.UUID = rows[0]["id"]
        return article_id

    async def source(self, document: str) -> uuid.UUID:
        """Another synthetic ``content_source``."""
        return await add_source(self.database, document)


async def add_source(database: SecretStr, document: str) -> uuid.UUID:
    """A synthetic ``content_source`` row."""
    values = {
        "authority": "Fixture authority",
        "document": document,
        "source_type": SourceType.CONSTITUTION,
        "version": "fixture-version-1",
        "effective_date": date(2026, 5, 1),
        "checksum": "sha256:" + "0" * 64,
        "licence_note": "Synthetic fixture source; not a real document.",
    }
    rows = await execute(
        database, insert(ContentSource).values(**values).returning(ContentSource.id)
    )
    source_id: uuid.UUID = rows[0]["id"]
    return source_id


async def _clear_content(database: SecretStr) -> None:
    await execute(database, delete(Article))
    await execute(database, delete(ContentSource))


@pytest.fixture
async def reader(client: AsyncClient, database: SecretStr) -> SignedIn:
    """A signed-in user; also the reviewer recorded on verified fixture rows."""
    return await sign_in(client, database, "reader@example.org")


@pytest.fixture
async def seeded(database: SecretStr, reader: SignedIn) -> AsyncIterator[Seeded]:
    await _clear_content(database)
    source_id = await add_source(database, f"fixture-document-{uuid.uuid4().hex}")
    yield Seeded(database, source_id, reader.user_id)
    await _clear_content(database)


def auth(user: SignedIn) -> dict[str, str]:
    return bearer(user.access_token)


@contextmanager
def statements(app: FastAPI) -> Iterator[list[str]]:
    """Every SQL statement the app's engine sends while the block runs."""
    seen: list[str] = []
    engine = app.state.database.engine.sync_engine

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)
