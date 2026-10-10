"""Institution response models — §9.8 (REQ-API-013), REQ-API-008, §11; ADR 0012.

A list item carries ``id``, ``name`` and the governance fields; the purpose,
basis and the power, function and limitation lists stay on the detail
(REQ-API-008). The detail adds every other §10 field of the ``institution``
row except ``reviewer_id``, and its ``source`` (§12). The lists keep their §11
shapes (``PowerList``, ``FunctionList``, ``LimitationList``).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_serializer

from app.db.models.enums import VerificationStatus
from app.schemas.jsonb.content import FunctionList, LimitationList, PowerList
from app.schemas.provenance import SourceProvenance, utc_whole_seconds


class InstitutionListItem(BaseModel):
    """``GET /institutions`` item: identifying and governance fields only (REQ-API-008)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: uuid.UUID
    name: str | None
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None
    source_id: uuid.UUID

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else utc_whole_seconds(value)


class InstitutionDetail(InstitutionListItem):
    """``GET /institutions/{id}``: every §10 field but ``reviewer_id``, plus its source."""

    purpose: str | None
    constitutional_basis: str | None
    powers: PowerList | None
    functions: FunctionList | None
    limitations: LimitationList | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    source: SourceProvenance

    @field_serializer("created_at", "updated_at")
    def _record_times(self, value: datetime) -> str:
        return utc_whole_seconds(value)
