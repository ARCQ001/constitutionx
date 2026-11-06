"""Learn module response models — ADR 0013 ("API contract", A6), REQ-API-008.

The contract is recorded in ADR 0013 only: §9.8 covers Articles, Cases, Institutions
and Concepts, not Learn.

A list item is the identifying and governance projection, plus ``article_count``; it
never carries ``objective`` or ``body`` (REQ-API-008). The detail is every §10 field of
``learning_module`` except ``reviewer_id``, the ``source`` it was taken from, and its
linked, served Articles, each with the identifying fields only: the app opens the
Article detail for the text. ``objective`` and ``body`` are returned as stored, ``null``
until a human authors them (ADR 0013, P3).

Timestamps are UTC ISO-8601 with ``Z`` at second precision, as in every content read
(``app/schemas/provenance.py``).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_serializer

from app.db.models.enums import VerificationStatus
from app.schemas.provenance import SourceProvenance
from app.schemas.provenance import utc_whole_seconds as _utc_whole_seconds


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LearnModuleListItem(_Response):
    """``GET /learn/modules`` item: identifying and governance fields only (REQ-API-008)."""

    id: uuid.UUID
    title: str | None
    topic: str | None
    order_index: int | None
    article_count: int
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None
    source_id: uuid.UUID

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)


class LearnModuleArticle(_Response):
    """A linked, served Article: the Articles list's identifying fields only."""

    id: uuid.UUID
    number: str
    part: str | None
    chapter: str | None
    title: str | None


class LearnModuleDetail(_Response):
    """``GET /learn/modules/{id}``: every §10 field but ``reviewer_id``, its source and
    its linked, served Articles."""

    id: uuid.UUID
    title: str | None
    topic: str | None
    order_index: int | None
    objective: str | None
    body: str | None
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None
    source_id: uuid.UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime
    source: SourceProvenance
    articles: list[LearnModuleArticle]

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)

    @field_serializer("created_at", "updated_at")
    def _record_times(self, value: datetime) -> str:
        return _utc_whole_seconds(value)
