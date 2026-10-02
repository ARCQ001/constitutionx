"""Fixtures for the Cases, Institutions and Concepts reads — §9.8 (REQ-API-013);
ADR 0012 (A6, OA8).

The three resources share one contract, so their tests are written once and
parametrized over a ``Resource`` description. The app, database, Redis and the
signed-in ``reader`` come from the Articles fixtures (which come from the
authentication fixtures).

Phase 5 has **no** content rows for these resources (OA8). Every row written
here is synthetic test data in the test database — visibly a fixture string,
never a real case, institution or concept (REQ-AGT-003) — and is removed
before and after each test.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, insert

from app.db.models.content import Article, Case, Concept, ContentSource, Institution
from app.db.models.enums import VerificationStatus
from app.schemas.jsonb.content import FunctionList, LimitationList, PowerItem, PowerList
from tests.articles.conftest import (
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

VERIFIED = VerificationStatus.VERIFIED
UNSERVED = (
    VerificationStatus.DRAFT,
    VerificationStatus.IN_REVIEW,
    VerificationStatus.REJECTED,
    VerificationStatus.SUPERSEDED,
    VerificationStatus.RETIRED,
)
REVIEWED_AT = datetime(2026, 10, 2, 12, 30, 45, 123456, tzinfo=UTC)
GOVERNANCE = frozenset({"id", "verification_status", "reviewed_at", "source_id"})
SOURCE_FIELDS = frozenset(
    {"id", "authority", "document", "source_type", "version", "effective_date"}
)


def _power(title: str) -> PowerItem:
    return PowerItem(
        title=title, description="Fixture description.", article_refs=[], citation_chunk_id=None
    )


@dataclass(frozen=True)
class Resource:
    """One §9.8 collection and what its tests need to know about it."""

    name: str
    model: type[Case] | type[Institution] | type[Concept]
    not_found: str
    identifying: frozenset[str]  # list fields besides the governance fields
    detail_only: dict[str, Any]  # detail fields → a synthetic stored value
    detail_json: dict[str, Any]  # the same fields as the API writes them

    @property
    def path(self) -> str:
        return f"/api/v1/{self.name}"

    @property
    def list_fields(self) -> frozenset[str]:
        return GOVERNANCE | self.identifying

    @property
    def detail_fields(self) -> frozenset[str]:
        return self.list_fields | set(self.detail_only) | {"created_at", "updated_at", "source"}


CASES = Resource(
    name="cases",
    model=Case,
    not_found="CASE_NOT_FOUND",
    identifying=frozenset({"name", "year"}),
    detail_only={
        "issue": "Fixture issue.",
        "facts_summary": "Fixture facts.",
        "judgment_summary": "Fixture judgment.",
        "significance": "Fixture significance.",
    },
    detail_json={
        "issue": "Fixture issue.",
        "facts_summary": "Fixture facts.",
        "judgment_summary": "Fixture judgment.",
        "significance": "Fixture significance.",
    },
)
_POWERS = {"items": [_power("Fixture power").model_dump()]}
INSTITUTIONS = Resource(
    name="institutions",
    model=Institution,
    not_found="INSTITUTION_NOT_FOUND",
    identifying=frozenset({"name"}),
    detail_only={
        "purpose": "Fixture purpose.",
        "constitutional_basis": "Fixture basis.",
        "powers": PowerList(items=[_power("Fixture power")]),
        "functions": FunctionList(items=[_power("Fixture power")]),
        "limitations": LimitationList(items=[_power("Fixture power")]),
    },
    detail_json={
        "purpose": "Fixture purpose.",
        "constitutional_basis": "Fixture basis.",
        "powers": _POWERS,
        "functions": _POWERS,
        "limitations": _POWERS,
    },
)
CONCEPTS = Resource(
    name="concepts",
    model=Concept,
    not_found="CONCEPT_NOT_FOUND",
    identifying=frozenset({"name"}),
    detail_only={"description": "Fixture description."},
    detail_json={"description": "Fixture description."},
)
RESOURCES = [CASES, INSTITUTIONS, CONCEPTS]
RESOURCE_IDS = [resource.name for resource in RESOURCES]


@dataclass(frozen=True)
class Content:
    """Writes synthetic rows for one test; all of them go when it ends."""

    database: SecretStr
    source_id: uuid.UUID
    reviewer_id: uuid.UUID

    async def add(
        self,
        resource: Resource,
        name: str | None,
        *,
        status: VerificationStatus = VERIFIED,
        **values: Any,
    ) -> uuid.UUID:
        """One synthetic row; ``verified`` rows get a reviewer and a review time."""
        reviewed = status is VERIFIED
        row = {
            "name": name,
            "source_id": self.source_id,
            "verification_status": status,
            "reviewer_id": self.reviewer_id if reviewed else None,
            "reviewed_at": REVIEWED_AT if reviewed else None,
            **resource.detail_only,
            **values,
        }
        model = resource.model
        rows = await execute(self.database, insert(model).values(**row).returning(model.id))
        row_id: uuid.UUID = rows[0]["id"]
        return row_id


async def _clear(database: SecretStr) -> None:
    for model in (Article, Case, Institution, Concept, ContentSource):
        await execute(database, delete(model))


@pytest.fixture
async def content(database: SecretStr, reader: SignedIn) -> AsyncIterator[Content]:
    await _clear(database)
    source_id = await add_source(database, f"fixture-document-{uuid.uuid4().hex}")
    yield Content(database, source_id, reader.user_id)
    await _clear(database)


@pytest.fixture(params=RESOURCES, ids=RESOURCE_IDS)
def resource(request: pytest.FixtureRequest) -> Resource:
    selected: Resource = request.param
    return selected
