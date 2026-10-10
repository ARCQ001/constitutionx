"""Cases Explorer endpoints — §9.7 (REQ-API-012), §9.8 (REQ-API-013); ADR 0012.

Thin, per §7.2, and ordered as the Articles routes are: bearer authentication
(``CurrentPrincipal``) first, so a request without a valid session is a 401
whatever else is wrong with it; then validation, so a 400 never counts; then
the §9.6 "Content reads" limit, 300 per minute per user, shared with every
content read; then the query. Only served Cases — ``verified`` — ever leave the
service (REQ-CNT-003). Phase 5 has no Case content (ADR 0012, OA8).

Responses keep the default ``Cache-Control: no-store`` (REQ-SEC-011); caching
is deferred to the offline cache (§31; ADR 0012, OA10).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.cases.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.rate_limit import RateLimiter
from app.schemas.cases import CaseDetail, CaseListItem
from app.schemas.envelope import Envelope, PageEnvelope

router = APIRouter(prefix="/cases", tags=["cases"])

# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
CaseId = Annotated[uuid.UUID, Path(alias="id")]


@router.get(
    "",
    response_model=PageEnvelope[CaseListItem],
    responses=error_responses(400, 401, 429, 503),
    summary="List Cases",
)
async def list_cases(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[CaseListItem]:
    """200 with one page of served Cases, list fields only (REQ-API-008)."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_cases(query)


@router.get(
    "/{id}",
    response_model=Envelope[CaseDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="A Case",
)
async def get_case(
    principal: CurrentPrincipal, case_id: CaseId, limiter: Limiter, service: Service
) -> Envelope[CaseDetail]:
    """200 with the Case and its source; 404 ``CASE_NOT_FOUND`` if it is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_case(case_id))
