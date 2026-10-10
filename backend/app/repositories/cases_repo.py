"""Case data access — §7.2, §9.8 (REQ-API-013), REQ-CNT-003, REQ-PERF-004; ADR 0012.

Database access only: no HTTP errors, no envelopes and no writes. Every query
sees only **served** rows: ``verified`` (REQ-CNT-003). ``case`` has no
supersession columns in §10 (ADR 0010, C7), so a replaced row is one whose
status is ``superseded`` and is excluded by the same condition.

A page costs two statements whatever its size, a count and the page itself,
and the page reads only the list columns, never the summaries (REQ-API-008).
A detail is one statement: the Case joined to its ``content_source``.

Order (§9.8): ``name`` or ``year``, either direction, rows without a value
last, then ``id`` ascending, so every page is stable.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Case, ContentSource
from app.db.models.enums import VerificationStatus

#: The columns of a list item, in ``CaseListItem`` order.
LIST_COLUMNS = (
    Case.id,
    Case.name,
    Case.year,
    Case.verification_status,
    Case.reviewed_at,
    Case.source_id,
)

#: One list row, typed as ``LIST_COLUMNS`` gives it.
ListRow = Row[
    tuple[uuid.UUID, str | None, int | None, VerificationStatus, datetime | None, uuid.UUID]
]

#: The §9.8 sort keys: the column each orders by.
SORT_COLUMNS = {"name": Case.name, "year": Case.year}


@dataclass(frozen=True, slots=True)
class CaseFilters:
    """The §9.8 allow-listed filter; ``None`` means not filtered."""

    year: int | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        conditions = [Case.verification_status == VerificationStatus.VERIFIED]
        if self.year is not None:
            conditions.append(Case.year == self.year)
        return conditions


class CasesRepository:
    """Served-Case queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self, filters: CaseFilters) -> int:
        statement = select(func.count()).select_from(Case).where(*filters.conditions())
        return int(await self._session.scalar(statement) or 0)

    async def page(
        self, filters: CaseFilters, *, sort: str, descending: bool, offset: int, limit: int
    ) -> Sequence[ListRow]:
        """One page of list columns, ordered by ``sort`` (a ``SORT_COLUMNS`` key)."""
        column = SORT_COLUMNS[sort]
        key = (column.desc() if descending else column.asc()).nulls_last()
        statement = (
            select(*LIST_COLUMNS)
            .where(*filters.conditions())
            .order_by(key, Case.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()

    async def find(self, case_id: uuid.UUID) -> tuple[Case, ContentSource] | None:
        """A served Case with its source, or None — one statement."""
        statement = (
            select(Case, ContentSource)
            .join(ContentSource, Case.source_id == ContentSource.id)
            .where(Case.id == case_id, Case.verification_status == VerificationStatus.VERIFIED)
        )
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])
