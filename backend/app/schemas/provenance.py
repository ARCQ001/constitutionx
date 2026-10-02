"""Provenance shared by every content read — §9.8 (REQ-API-013), §12; ADR 0012.

Every content detail names the ``content_source`` it was taken from in the
same shape, and every content timestamp is written the same way: UTC
ISO-8601 with ``Z`` at second precision (§9.1; ADR 0011, C9).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict

from app.db.models.content import ContentSource
from app.db.models.enums import SourceType


def utc_whole_seconds(value: datetime) -> str:
    """``2026-10-02T12:30:45Z``: UTC, second precision."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class SourceProvenance(BaseModel):
    """The ``content_source`` a content item was taken from (§12)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: uuid.UUID
    authority: str
    document: str
    source_type: SourceType | None
    version: str
    effective_date: date | None

    @classmethod
    def of(cls, source: ContentSource) -> SourceProvenance:
        return cls(
            id=source.id,
            authority=source.authority,
            document=source.document,
            source_type=source.source_type,
            version=source.version,
            effective_date=source.effective_date,
        )
