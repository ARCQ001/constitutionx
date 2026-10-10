"""Institutions Explorer endpoints — §9.7 (REQ-API-012), §9.8 (REQ-API-013); ADR 0012.

Thin, per §7.2, and ordered as the Articles routes are: bearer authentication
(``CurrentPrincipal``) first, so a request without a valid session is a 401
whatever else is wrong with it; then validation, so a 400 never counts; then
the §9.6 "Content reads" limit, 300 per minute per user, shared with every
content read; then the query. Only served Institutions — ``verified`` — ever
leave the service (REQ-CNT-003). Phase 5 has no Institution content
(ADR 0012, OA8).

Responses keep the default ``Cache-Control: no-store`` (REQ-SEC-011); caching
is deferred to the offline cache (§31; ADR 0012, OA10).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.institutions.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope, PageEnvelope
from app.schemas.institutions import InstitutionDetail, InstitutionListItem

router = APIRouter(prefix="/institutions", tags=["institutions"])

# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
InstitutionId = Annotated[uuid.UUID, Path(alias="id")]


@router.get(
    "",
    response_model=PageEnvelope[InstitutionListItem],
    responses=error_responses(400, 401, 429, 503),
    summary="List Institutions",
)
async def list_institutions(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[InstitutionListItem]:
    """200 with one page of served Institutions, list fields only (REQ-API-008)."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_institutions(query)


@router.get(
    "/{id}",
    response_model=Envelope[InstitutionDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="An Institution",
)
async def get_institution(
    principal: CurrentPrincipal,
    institution_id: InstitutionId,
    limiter: Limiter,
    service: Service,
) -> Envelope[InstitutionDetail]:
    """200 with the Institution and its source; 404 ``INSTITUTION_NOT_FOUND`` if not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_institution(institution_id))
