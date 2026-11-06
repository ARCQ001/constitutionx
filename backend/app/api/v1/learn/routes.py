"""Learn module endpoints — ADR 0013 ("API contract", A5, A6); §9.4, §9.6.

Thin, per §7.2, and in the order of the other content reads. Both routes are
bearer-protected through ``CurrentPrincipal``, which runs first, so a request without a
valid session is a 401 whatever else is wrong with it. The request is then validated
(``ListQuery``, or the ``{id}`` path parameter): a 400 never counts against the limit.
The §9.6 "Content reads" limit, 300 per minute per user and shared with the other
content reads, applies next, before the query, and records its decision for the
``X-RateLimit-*`` headers. Only ``verified`` modules, and through them only served
Articles, ever leave the service.

Responses keep the default ``Cache-Control: no-store`` (REQ-SEC-011). Caching is
deferred to the offline slice (ADR 0013, "Deferred").

The OpenAPI document names the 400 ``VALIDATION_FAILED`` envelope and a ``default``
error response, so FastAPI does not advertise the 422 these routes never return
(``app/api/v1/responses.py``).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.learn.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope, PageEnvelope
from app.schemas.learn import LearnModuleDetail, LearnModuleListItem

router = APIRouter(prefix="/learn/modules", tags=["learn"])

# Module level: postponed annotations resolve only names FastAPI can see here.
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ModuleId = Annotated[uuid.UUID, Path(alias="id")]


@router.get(
    "",
    response_model=PageEnvelope[LearnModuleListItem],
    responses=error_responses(400, 401, 429, 503),
    summary="List Learn modules",
)
async def list_learn_modules(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[LearnModuleListItem]:
    """200 with one page of verified modules, list fields only (REQ-API-008)."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_modules(query)


@router.get(
    "/{id}",
    response_model=Envelope[LearnModuleDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="A Learn module",
)
async def get_learn_module(
    principal: CurrentPrincipal, module_id: ModuleId, limiter: Limiter, service: Service
) -> Envelope[LearnModuleDetail]:
    """200 with the module, its source and its served Articles; 404 ``RESOURCE_NOT_FOUND``
    if it is not served."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_module(module_id))
