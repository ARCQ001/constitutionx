"""Health endpoints — §9.7 (REQ-API-012), REQ-OBS-005.

Liveness answers "is this process running". Readiness answers "can it serve
traffic", which means every registered dependency responded. Both use the §9.2
envelope. Neither requires authentication and neither reveals provider detail.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict

from app.core.deps import get_readiness_registry
from app.core.readiness import CheckStatus, ReadinessRegistry
from app.core.request_context import get_request_id

router = APIRouter(prefix="/health", tags=["health"])


class LivenessData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


class DependencyCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    status: CheckStatus


class ReadinessData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    checks: list[DependencyCheck]


class Envelope(BaseModel):
    """§9.2 success envelope."""

    model_config = ConfigDict(extra="forbid")

    data: LivenessData | ReadinessData
    meta: dict[str, str]


@router.get("/live", response_model=Envelope, summary="Liveness probe")
async def live() -> Envelope:
    """Returns 200 whenever the process can serve a request."""
    return Envelope(data=LivenessData(status="alive"), meta={})


@router.get("/ready", response_model=Envelope, summary="Readiness probe")
async def ready(
    response: Response,
    registry: Annotated[ReadinessRegistry, Depends(get_readiness_registry)],
) -> Envelope:
    """Returns 200 when every dependency is up, 503 otherwise.

    The body names each dependency and whether it is up or down. It never
    carries the underlying provider error (REQ-OBS-005, REQ-API-003).
    """
    report = await registry.evaluate()
    if not report.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Envelope(
        data=ReadinessData(
            status="ready" if report.ready else "not_ready",
            checks=[
                DependencyCheck(name=check.name, status=check.status) for check in report.checks
            ],
        ),
        meta={"request_id": get_request_id()},
    )
