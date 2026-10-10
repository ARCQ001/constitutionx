"""Institutions Explorer reads — §9.8 (REQ-API-013), REQ-CNT-003; ADR 0012.

Read-only and deterministic: the service turns repository rows into the §9.8
response models and decides "not found". An Institution that exists but is
not served is not found, exactly like one that does not exist (§9.8). Phase 5
has no Institution content (ADR 0012, OA8), so in production every list is
honestly empty.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.repositories.institutions_repo import LIST_COLUMNS, InstitutionsRepository
from app.schemas.envelope import PageEnvelope
from app.schemas.institutions import InstitutionDetail, InstitutionListItem
from app.schemas.provenance import SourceProvenance

_LIST_FIELDS = tuple(column.key for column in LIST_COLUMNS)


@dataclass(frozen=True, slots=True)
class InstitutionListQuery:
    """A validated ``GET /institutions`` request (§9.4, §9.8)."""

    page: PageParams
    descending: bool = False


class InstitutionsService:
    """The Institutions Explorer's read use cases, over one request's repository."""

    def __init__(self, repo: InstitutionsRepository) -> None:
        self._repo = repo

    async def list_institutions(
        self, query: InstitutionListQuery
    ) -> PageEnvelope[InstitutionListItem]:
        """One bounded page of served Institutions and its §9.4 ``meta``."""
        total = await self._repo.count()
        rows = await self._repo.page(
            descending=query.descending, offset=query.page.offset, limit=query.page.limit
        )
        items = [InstitutionListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_institution(self, institution_id: uuid.UUID) -> InstitutionDetail:
        """A served Institution with its provenance; ``INSTITUTION_NOT_FOUND`` otherwise."""
        found = await self._repo.find(institution_id)
        if found is None:
            raise AppError(ErrorCode.INSTITUTION_NOT_FOUND)
        institution, source = found
        return InstitutionDetail(
            id=institution.id,
            name=institution.name,
            verification_status=institution.verification_status,
            reviewed_at=institution.reviewed_at,
            source_id=institution.source_id,
            purpose=institution.purpose,
            constitutional_basis=institution.constitutional_basis,
            powers=institution.powers,
            functions=institution.functions,
            limitations=institution.limitations,
            created_at=institution.created_at,
            updated_at=institution.updated_at,
            source=SourceProvenance.of(source),
        )
