"""Article response models — §9.8 (REQ-API-013), REQ-API-008; ADR 0012.

A list item is the light projection: the identifying fields and the
governance fields, never ``official_text``, ``simplified_explanation`` or
``key_points`` (REQ-API-008). The detail adds every other §10 field of the
``article`` row except ``reviewer_id``, and the ``source`` it was taken from
(provenance, §12). The reviewer's user id is not exposed: provenance is the
source and the review state, not a person's account.

Timestamps are UTC ISO-8601 with ``Z`` at second precision, as in the
authentication responses (§9.1; ADR 0011, C9).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_serializer

from app.db.models.enums import SourceType, VerificationStatus
from app.schemas.jsonb.content import KeyPoints


def _utc_whole_seconds(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceProvenance(_Response):
    """The ``content_source`` an Article was taken from (§12)."""

    id: uuid.UUID
    authority: str
    document: str
    source_type: SourceType | None
    version: str
    effective_date: date | None


class ArticleListItem(_Response):
    """``GET /articles`` item: identifying and governance fields only (REQ-API-008)."""

    id: uuid.UUID
    number: str
    part: str | None
    chapter: str | None
    title: str | None
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None
    source_id: uuid.UUID

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)


class ArticleDetail(ArticleListItem):
    """``GET /articles/{id}``: every §10 field but ``reviewer_id``, plus its source."""

    official_text: str | None
    simplified_explanation: str | None
    key_points: KeyPoints | None
    supersedes_id: uuid.UUID | None
    superseded_by_id: uuid.UUID | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    source: SourceProvenance

    @field_serializer("created_at", "updated_at")
    def _record_times(self, value: datetime) -> str:
        return _utc_whole_seconds(value)
