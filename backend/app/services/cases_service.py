"""Cases Explorer reads — §9.8 (REQ-API-013), REQ-CNT-003; ADR 0012.

Read-only and deterministic: the service turns repository rows into the §9.8
response models and decides "not found". A Case that exists but is not served
is not found, exactly like one that does not exist (§9.8). Phase 5 has no Case
content (ADR 0012, OA8), so in production every list is honestly empty.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.repositories.cases_repo import LIST_COLUMNS, CaseFilters, CasesRepository
from app.schemas.cases import CaseDetail, CaseListItem
from app.schemas.envelope import PageEnvelope
from app.schemas.provenance import SourceProvenance

_LIST_FIELDS = tuple(column.key for column in LIST_COLUMNS)


@dataclass(frozen=True, slots=True)
class CaseListQuery:
    """A validated ``GET /cases`` request (§9.4, §9.8); ``None`` means not filtered."""

    page: PageParams
    year: int | None = None
    sort: str = "name"
    descending: bool = False


class CasesService:
    """The Cases Explorer's read use cases, over one request's repository."""

    def __init__(self, repo: CasesRepository) -> None:
        self._repo = repo

    async def list_cases(self, query: CaseListQuery) -> PageEnvelope[CaseListItem]:
        """One bounded page of served Cases and its §9.4 ``meta``."""
        filters = CaseFilters(year=query.year)
        total = await self._repo.count(filters)
        rows = await self._repo.page(
            filters,
            sort=query.sort,
            descending=query.descending,
            offset=query.page.offset,
            limit=query.page.limit,
        )
        items = [CaseListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_case(self, case_id: uuid.UUID) -> CaseDetail:
        """A served Case with its provenance; ``CASE_NOT_FOUND`` otherwise."""
        found = await self._repo.find(case_id)
        if found is None:
            raise AppError(ErrorCode.CASE_NOT_FOUND)
        case, source = found
        return CaseDetail(
            id=case.id,
            name=case.name,
            year=case.year,
            verification_status=case.verification_status,
            reviewed_at=case.reviewed_at,
            source_id=case.source_id,
            issue=case.issue,
            facts_summary=case.facts_summary,
            judgment_summary=case.judgment_summary,
            significance=case.significance,
            created_at=case.created_at,
            updated_at=case.updated_at,
            source=SourceProvenance.of(source),
        )
