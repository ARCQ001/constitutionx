"""Fixtures for the Role Play endpoints — §19, ADR 0015.

The app, test database, Redis database 15, the signed-in ``reader`` and a content source
come from the Learn fixtures (behind the existing target guard). Every row written here is
**synthetic** (REQ-AGT-003): role names, situations, options and explanations are visibly
fixture strings, and nothing is a review — rows are written directly as ``verified`` or not.

The tree (one scenario):

    start ──"Fixture lawful option"  (permitted, +5)──▶ middle
          ──"Fixture unlawful option" (prohibited, -3)──▶ middle   (REQ-RP-007: not a dead end)
    middle ──"Fixture closing option" (permitted, +4)──▶ end (terminal)

Clean-up: sessions (steps and durable records cascade) and the role tree are removed before
the Learn fixtures remove the source and the ``database`` fixture removes the users.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, insert, update

from app.db.models.enums import VerificationStatus
from app.db.models.role_play import (
    DecisionNode,
    DecisionOption,
    DecisionOutcome,
    DecisionOutcomeStatus,
    Role,
    RolePlayScenario,
    RolePlaySession,
)
from app.schemas.jsonb.citation import CitationList
from tests.articles.conftest import REVIEWED_AT
from tests.auth.conftest import SignedIn, execute
from tests.learn.conftest import (
    Learn,
    app,
    app_for,
    auth_database_url,
    auth_settings,
    client,
    client_for,
    database,
    learn,
    reader,
    test_database_url,
)

__all__ = [
    "app",
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client",
    "client_for",
    "database",
    "learn",
    "reader",
    "test_database_url",
]

SCENARIOS = "/api/v1/role-play/scenarios"
ROLES = "/api/v1/role-play/roles"
SESSIONS = "/api/v1/role-play/sessions"


def key() -> dict[str, str]:
    return {"Idempotency-Key": f"test-{uuid.uuid4()}"}


@dataclass(frozen=True)
class Tree:
    scenario_id: uuid.UUID
    start: uuid.UUID
    middle: uuid.UUID
    end: uuid.UUID
    lawful: uuid.UUID
    unlawful: uuid.UUID
    closing: uuid.UUID


def _citations(source_id: uuid.UUID) -> CitationList:
    return CitationList.model_validate(
        {
            "citations": [
                {
                    "citation_id": uuid.uuid4(),
                    "chunk_id": "fixture-chunk",
                    "source_id": source_id,
                    "document": "Fixture document",
                    "authority": "Fixture authority",
                    "version": "fixture",
                    "article": "21",
                    "part": "III",
                    "clause": None,
                    "page": 11,
                    "media_id": None,
                    "start_seconds": None,
                    "effective_date": None,
                }
            ]
        }
    )


@dataclass(frozen=True)
class RolePlay:
    """Writes synthetic roles and scenario trees; all of them go when a test ends."""

    database: SecretStr
    source_id: uuid.UUID
    reviewer_id: uuid.UUID

    async def _insert(self, model: Any, **values: Any) -> uuid.UUID:
        rows = await execute(self.database, insert(model).values(**values).returning(model.id))
        row_id: uuid.UUID = rows[0]["id"]
        return row_id

    def _review(self, verified: bool) -> dict[str, Any]:
        return {
            "verification_status": VerificationStatus.VERIFIED
            if verified
            else VerificationStatus.DRAFT,
            "reviewer_id": self.reviewer_id if verified else None,
            "reviewed_at": REVIEWED_AT if verified else None,
        }

    async def role(self, name: str = "Fixture role", *, verified: bool = True) -> uuid.UUID:
        return await self._insert(
            Role,
            name=name,
            description="Fixture role description",
            constitutional_basis="Fixture basis",
            source_id=self.source_id,
            **self._review(verified),
        )

    async def tree(
        self,
        role_id: uuid.UUID,
        *,
        title: str = "Fixture scenario",
        verified: bool = True,
        version: str = "1",
        supersedes_id: uuid.UUID | None = None,
    ) -> Tree:
        scenario_id = await self._insert(
            RolePlayScenario,
            role_id=role_id,
            title=title,
            description="Fixture scenario description",
            version=version,
            supersedes_id=supersedes_id,
            **self._review(verified),
        )
        nodes = []
        for name in ("start", "middle", "end"):
            nodes.append(
                await self._insert(
                    DecisionNode,
                    scenario_id=scenario_id,
                    situation=f"Fixture situation {name}",
                    is_terminal=name == "end",
                )
            )
        start, middle, end = nodes
        lawful = await self._option(start, "Fixture lawful option", 0)
        unlawful = await self._option(start, "Fixture unlawful option", 1)
        closing = await self._option(middle, "Fixture closing option", 0)
        await self._outcome(lawful, DecisionOutcomeStatus.PERMITTED, 5, middle)
        await self._outcome(unlawful, DecisionOutcomeStatus.PROHIBITED, -3, middle)
        await self._outcome(closing, DecisionOutcomeStatus.PERMITTED, 4, end)
        return Tree(scenario_id, start, middle, end, lawful, unlawful, closing)

    async def _option(self, node_id: uuid.UUID, title: str, order: int) -> uuid.UUID:
        return await self._insert(
            DecisionOption,
            node_id=node_id,
            title=title,
            action=f"{title} action",
            order_index=order,
        )

    async def _outcome(
        self, option_id: uuid.UUID, status: DecisionOutcomeStatus, delta: int, next_node: uuid.UUID
    ) -> None:
        await self._insert(
            DecisionOutcome,
            option_id=option_id,
            status=status,
            explanation=f"Fixture explanation ({status.value})",
            consequence=f"Fixture consequence ({status.value})",
            next_node_id=next_node,
            score_delta=delta,
            citations=_citations(self.source_id),
        )

    async def withdraw(self, scenario_id: uuid.UUID) -> None:
        await execute(
            self.database,
            update(RolePlayScenario)
            .where(RolePlayScenario.id == scenario_id)
            .values(verification_status=VerificationStatus.SUPERSEDED),
        )


async def _clear(database: SecretStr) -> None:
    await execute(database, delete(RolePlaySession))
    await execute(database, update(DecisionOutcome).values(next_node_id=None))
    await execute(database, delete(Role))


@pytest.fixture
async def role_play(learn: Learn, reader: SignedIn) -> AsyncIterator[RolePlay]:
    await _clear(learn.database)
    yield RolePlay(learn.database, learn.articles.source_id, reader.user_id)
    await _clear(learn.database)
