"""Concept data access — §7.2, §9.8 (REQ-API-013), REQ-CNT-003, REQ-PERF-004; ADR 0012.

Database access only: no HTTP errors, no envelopes and no writes. Every query
sees only **served** rows: ``verified`` (REQ-CNT-003). ``concept`` has no
supersession columns in §10 (ADR 0010, C7), so a replaced row is one whose
status is ``superseded`` and is excluded by the same condition.

A page costs two statements whatever its size, a count and the page itself,
and the page reads only the list columns, never the description
(REQ-API-008). A detail is one statement: the Concept joined to its
``content_source``.

Order (§9.8): ``name``, either direction, rows without one last, then ``id``
ascending, so every page is stable.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Concept, ContentSource
from app.db.models.enums import VerificationStatus

#: The columns of a list item, in ``ConceptListItem`` order.
LIST_COLUMNS = (
    Concept.id,
    Concept.name,
    Concept.verification_status,
    Concept.reviewed_at,
    Concept.source_id,
)

#: One list row, typed as ``LIST_COLUMNS`` gives it.
ListRow = Row[tuple[uuid.UUID, str | None, VerificationStatus, datetime | None, uuid.UUID]]


def _served() -> ColumnElement[bool]:
    return Concept.verification_status == VerificationStatus.VERIFIED


class ConceptsRepository:
    """Served-Concept queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self) -> int:
        statement = select(func.count()).select_from(Concept).where(_served())
        return int(await self._session.scalar(statement) or 0)

    async def page(self, *, descending: bool, offset: int, limit: int) -> Sequence[ListRow]:
        """One page of list columns, by ``name``."""
        key = (Concept.name.desc() if descending else Concept.name.asc()).nulls_last()
        statement = (
            select(*LIST_COLUMNS)
            .where(_served())
            .order_by(key, Concept.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()

    async def find(self, concept_id: uuid.UUID) -> tuple[Concept, ContentSource] | None:
        """A served Concept with its source, or None — one statement."""
        statement = (
            select(Concept, ContentSource)
            .join(ContentSource, Concept.source_id == ContentSource.id)
            .where(Concept.id == concept_id, _served())
        )
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])
