"""Health endpoints — §9.7 (REQ-API-012), REQ-OBS-005.

Liveness answers "is this process running". Readiness answers "can it serve
traffic", which means every registered dependency responded. Success uses the
§9.2 envelope; a failed readiness check is the §9.2 error envelope with code
``UPSTREAM_UNAVAILABLE``. Neither requires authentication and neither reveals
provider detail.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.core.deps import get_readiness_registry
from app.core.errors import AppError, ErrorCode
from app.core.readiness import CheckStatus, ReadinessRegistry
from app.schemas.envelope import Envelope, ErrorDetail, ErrorEnvelope

router = APIRouter(prefix="/health", tags=["health"])

_NOT_READY: dict[int | str, dict[str, Any]] = {
    503: {"model": ErrorEnvelope, "description": "A dependency is down"}
}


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


@router.get("/live", response_model=Envelope[LivenessData], summary="Liveness probe")
async def live() -> Envelope[LivenessData]:
    """Returns 200 whenever the process can serve a request."""
    return Envelope(data=LivenessData(status="alive"))


@router.get(
    "/ready",
    response_model=Envelope[ReadinessData],
    responses=_NOT_READY,
    summary="Readiness probe",
)
async def ready(
    registry: Annotated[ReadinessRegistry, Depends(get_readiness_registry)],
) -> Envelope[ReadinessData]:
    """Returns 200 when every dependency is up, 503 otherwise.

    The 503 lists each dependency as a ``details`` entry — ``field`` is the
    dependency name, ``issue`` is ``up`` or ``down``. It never carries the
    underlying provider error (REQ-OBS-005, REQ-API-003).
    """
    report = await registry.evaluate()
    if not report.ready:
        raise AppError(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            details=[
                ErrorDetail(field=check.name, issue=check.status.value) for check in report.checks
            ],
        )
    return Envelope(
        data=ReadinessData(
            status="ready",
            checks=[
                DependencyCheck(name=check.name, status=check.status) for check in report.checks
            ],
        )
    )
