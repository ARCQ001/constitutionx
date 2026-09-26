"""Citation — §16.1 — and ``CitationList`` — §11.

Shared by the Scenario Engine and Role Play, which REQ-MOD-003 permits ("MAY
share ... the Citation service"); nothing else crosses between them.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from app.schemas.jsonb.base import JsonbModel


class Citation(JsonbModel):
    """§16.1 — ``scenario_rule.citation`` and the element of every citation list."""

    citation_id: UUID
    chunk_id: str
    source_id: UUID
    document: str
    authority: str
    version: str
    article: str | None
    part: str | None
    clause: str | None
    page: int | None
    media_id: UUID | None
    start_seconds: float | None
    effective_date: date | None


class CitationList(JsonbModel):
    """``decision_outcome.citations``."""

    citations: list[Citation]
