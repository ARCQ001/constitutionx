"""The Cases, Institutions and Concepts repositories on a migrated database —
§9.8 (REQ-API-013), REQ-CNT-003, REQ-API-008; ADR 0012.

Each test runs in a transaction that is rolled back. Rows carry a name prefix
of their own, and counts are compared before and after, so nothing else in the
database can change the answer. Every value is synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Case, Concept, Institution
from app.db.models.enums import VerificationStatus
from app.repositories import cases_repo, concepts_repo, institutions_repo
from app.repositories.cases_repo import CaseFilters, CasesRepository
from app.repositories.concepts_repo import ConceptsRepository
from app.repositories.institutions_repo import InstitutionsRepository
from tests.database import factories

VERIFIED = VerificationStatus.VERIFIED


async def _row(session: AsyncSession, model: Any, name: str | None, **values: Any) -> uuid.UUID:
    source = await factories.source(session)
    status = values.pop("verification_status", VERIFIED)
    reviewer = (await factories.user(session)).id if status is VERIFIED else None
    row = await factories.add(
        session,
        model(
            name=name,
            source_id=source.id,
            verification_status=status,
            reviewer_id=reviewer,
            **values,
        ),
    )
    row_id: uuid.UUID = row.id
    return row_id


def _prefix() -> str:
    return f"fixture-{uuid.uuid4().hex[:10]}"


async def test_cases_serve_verified_rows_only_and_filter_by_year(session: AsyncSession) -> None:
    repo = CasesRepository(session)
    year = 1000 + uuid.uuid4().int % 900  # a year no other row in this transaction uses
    before = await repo.count(CaseFilters())
    served = await _row(session, Case, "Fixture A", year=year)
    for status in (VerificationStatus.DRAFT, VerificationStatus.SUPERSEDED):
        await _row(session, Case, "Fixture B", year=year, verification_status=status)

    rows = await repo.page(
        CaseFilters(year=year), sort="year", descending=False, offset=0, limit=10
    )

    assert await repo.count(CaseFilters()) == before + 1
    assert [row.id for row in rows] == [served]
    assert tuple(rows[0]._fields) == tuple(c.key for c in cases_repo.LIST_COLUMNS)


async def test_cases_order_by_name_or_year_with_blanks_last(session: AsyncSession) -> None:
    prefix = _prefix()
    year = 1000 + uuid.uuid4().int % 900
    for suffix, offset in (("b", 2), ("a", None), ("c", 1)):
        await _row(
            session, Case, f"{prefix}-{suffix}", year=None if offset is None else year + offset
        )
    repo = CasesRepository(session)

    def mine(rows: Any) -> list[str]:
        return [row.name for row in rows if row.name and row.name.startswith(prefix)]

    by_year = await repo.page(CaseFilters(), sort="year", descending=False, offset=0, limit=100)
    by_year_desc = await repo.page(CaseFilters(), sort="year", descending=True, offset=0, limit=100)
    by_name_desc = await repo.page(CaseFilters(), sort="name", descending=True, offset=0, limit=100)

    assert mine(by_year) == [f"{prefix}-c", f"{prefix}-b", f"{prefix}-a"]
    assert mine(by_year_desc) == [f"{prefix}-b", f"{prefix}-c", f"{prefix}-a"]
    assert mine(by_name_desc) == [f"{prefix}-c", f"{prefix}-b", f"{prefix}-a"]


async def test_institutions_serve_verified_rows_by_name(session: AsyncSession) -> None:
    repo = InstitutionsRepository(session)
    prefix = _prefix()
    before = await repo.count()
    for suffix in ("b", "a"):
        await _row(session, Institution, f"{prefix}-{suffix}")
    await _row(
        session, Institution, f"{prefix}-draft", verification_status=VerificationStatus.DRAFT
    )

    rows = await repo.page(descending=False, offset=0, limit=100)
    rows_desc = await repo.page(descending=True, offset=0, limit=100)

    assert await repo.count() == before + 2
    names = [r.name for r in rows if r.name and r.name.startswith(prefix)]
    names_desc = [r.name for r in rows_desc if r.name and r.name.startswith(prefix)]
    assert names == [f"{prefix}-a", f"{prefix}-b"]
    assert names_desc == [f"{prefix}-b", f"{prefix}-a"]
    assert tuple(rows[0]._fields) == tuple(c.key for c in institutions_repo.LIST_COLUMNS)


async def test_concepts_serve_verified_rows_by_name(session: AsyncSession) -> None:
    repo = ConceptsRepository(session)
    prefix = _prefix()
    before = await repo.count()
    for suffix in ("b", "a"):
        await _row(session, Concept, f"{prefix}-{suffix}")
    await _row(
        session, Concept, f"{prefix}-retired", verification_status=VerificationStatus.RETIRED
    )

    rows = await repo.page(descending=False, offset=0, limit=100)

    assert await repo.count() == before + 2
    assert [r.name for r in rows if r.name and r.name.startswith(prefix)] == [
        f"{prefix}-a",
        f"{prefix}-b",
    ]
    assert tuple(rows[0]._fields) == tuple(c.key for c in concepts_repo.LIST_COLUMNS)


async def test_find_returns_a_served_row_with_its_source(session: AsyncSession) -> None:
    cases, institutions, concepts = (
        CasesRepository(session),
        InstitutionsRepository(session),
        ConceptsRepository(session),
    )
    finders: list[tuple[Any, Any]] = [
        (Case, cases.find),
        (Institution, institutions.find),
        (Concept, concepts.find),
    ]

    for model, find in finders:
        served = await _row(session, model, "Fixture A")
        draft = await _row(
            session, model, "Fixture B", verification_status=VerificationStatus.DRAFT
        )
        found = await find(served)
        assert found is not None
        row, source = found
        assert (row.id, source.id) == (served, row.source_id)
        assert await find(draft) is None
        assert await find(uuid.uuid4()) is None
