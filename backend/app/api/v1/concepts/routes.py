"""Constitutional Concepts endpoints — §9.7 (REQ-API-012), §9.8 (REQ-API-013); ADR 0012.

Thin, per §7.2, and ordered as the Articles routes are: bearer authentication
(``CurrentPrincipal``) first, so a request without a valid session is a 401
whatever else is wrong with it; then validation, so a 400 never counts; then
the §9.6 "Content reads" limit, 300 per minute per user, shared with every
content read; then the query. Only served Concepts — ``verified`` — ever leave
the service (REQ-CNT-003). Phase 5 has no Concept content (ADR 0012, OA8).

Responses keep the default ``Cache-Control: no-store`` (REQ-SEC-011); caching
is deferred to the offline cache (§31; ADR 0012, OA10).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.concepts.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.rate_limit import RateLimiter
from app.schemas.concepts import ConceptDetail, ConceptListItem
from app.schemas.envelope import Envelope, PageEnvelope

router = APIRouter(prefix="/concepts", tags=["concepts"])

# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ConceptId = Annotated[uuid.UUID, Path(alias="id")]


@router.get(
    "",
    response_model=PageEnvelope[ConceptListItem],
    responses=error_responses(400, 401, 429, 503),
    summary="List Concepts",
)
async def list_concepts(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[ConceptListItem]:
    """200 with one page of served Concepts, list fields only (REQ-API-008)."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_concepts(query)


@router.get(
    "/{id}",
    response_model=Envelope[ConceptDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="A Concept",
)
async def get_concept(
    principal: CurrentPrincipal, concept_id: ConceptId, limiter: Limiter, service: Service
) -> Envelope[ConceptDetail]:
    """200 with the Concept and its source; 404 ``CONCEPT_NOT_FOUND`` if it is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_concept(concept_id))
