"""Constitutional Concepts reads — §9.8 (REQ-API-013), REQ-CNT-003; ADR 0012.

Read-only and deterministic: the service turns repository rows into the §9.8
response models and decides "not found". A Concept that exists but is not
served is not found, exactly like one that does not exist (§9.8). Phase 5 has
no Concept content (ADR 0012, OA8), so in production every list is honestly
empty.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.repositories.concepts_repo import LIST_COLUMNS, ConceptsRepository
from app.schemas.concepts import ConceptDetail, ConceptListItem
from app.schemas.envelope import PageEnvelope
from app.schemas.provenance import SourceProvenance

_LIST_FIELDS = tuple(column.key for column in LIST_COLUMNS)


@dataclass(frozen=True, slots=True)
class ConceptListQuery:
    """A validated ``GET /concepts`` request (§9.4, §9.8)."""

    page: PageParams
    descending: bool = False


class ConceptsService:
    """The Constitutional Concepts read use cases, over one request's repository."""

    def __init__(self, repo: ConceptsRepository) -> None:
        self._repo = repo

    async def list_concepts(self, query: ConceptListQuery) -> PageEnvelope[ConceptListItem]:
        """One bounded page of served Concepts and its §9.4 ``meta``."""
        total = await self._repo.count()
        rows = await self._repo.page(
            descending=query.descending, offset=query.page.offset, limit=query.page.limit
        )
        items = [ConceptListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_concept(self, concept_id: uuid.UUID) -> ConceptDetail:
        """A served Concept with its provenance; ``CONCEPT_NOT_FOUND`` otherwise."""
        found = await self._repo.find(concept_id)
        if found is None:
            raise AppError(ErrorCode.CONCEPT_NOT_FOUND)
        concept, source = found
        return ConceptDetail(
            id=concept.id,
            name=concept.name,
            verification_status=concept.verification_status,
            reviewed_at=concept.reviewed_at,
            source_id=concept.source_id,
            description=concept.description,
            created_at=concept.created_at,
            updated_at=concept.updated_at,
            source=SourceProvenance.of(source),
        )
