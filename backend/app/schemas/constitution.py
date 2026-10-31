"""Whole-Constitution Learn responses — ADR 0019 (proposed).

Official text, its layout and its provenance are carried apart from the explanation, which is a
separate resource (``ExplanationOut``) with its own review state. ``legal_status`` says only
what the edition prints. Pages are PDF pages; ``printed_on_page`` lists only numbers the PDF
itself prints.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_serializer

from app.db.models.enums import VerificationStatus
from app.schemas.jsonb.constitution import ExplanationBody, SourceNotes, SourcePages, Structure
from app.schemas.provenance import SourceProvenance
from app.schemas.provenance import utc_whole_seconds as _utc_whole_seconds

ItemKind = Literal[
    "preamble", "part", "chapter", "subheading", "article", "schedule", "schedule_part", "appendix"
]


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Edition(_Response):
    """The one edition Learn reads (``content_source``), shown wherever text is shown."""

    source_id: uuid.UUID
    authority: str
    document: str
    version: str
    effective_date: date | None
    checksum: str | None


class Crumb(_Response):
    """A pointer to a unit or an Article: enough to show it and open it."""

    kind: ItemKind
    id: uuid.UUID | None
    key: str
    ident: str
    number: str | None
    title: str | None


class OutlineItem(_Response):
    kind: ItemKind
    id: uuid.UUID | None  # None: a heading synthesized from ``article.part`` (no unit loaded)
    key: str
    ident: str
    number: str | None
    title: str | None
    legal_status: str | None
    depth: int
    has_text: bool
    has_explanation: bool


class Outline(_Response):
    edition: Edition | None
    items: list[OutlineItem]


class UnitDetail(_Response):
    id: uuid.UUID
    key: str
    kind: ItemKind
    ident: str
    title: str | None
    contents_title: str | None
    legal_status: str
    official_text: str | None
    layout: str
    indents: list[int] | None
    # ``layout = 'structured'``: oaths, tables and lists, beside the unchanged official text
    structure: Structure | None
    source_pages: SourcePages
    notes: SourceNotes
    location: list[Crumb]
    children: list[Crumb]
    has_explanation: bool
    previous: Crumb | None
    next: Crumb | None
    edition: Edition


class Related(_Response):
    target: Crumb
    reason: Literal["mentioned_in_text"]


class ArticleReading(_Response):
    """``GET /constitution/articles/{id}``: everything the reader shows for one Article."""

    id: uuid.UUID
    number: str
    title: str | None
    contents_title: str | None
    body_title: str | None
    part: str | None
    chapter: str | None
    legal_status: str | None
    official_text: str | None
    layout: str
    indents: list[int] | None
    structure: Structure | None
    source_pages: SourcePages | None
    notes: SourceNotes | None
    location: list[Crumb]
    previous: Crumb | None
    next: Crumb | None
    related: list[Related]
    has_explanation: bool
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None
    source: SourceProvenance

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)


class ExplanationOut(_Response):
    """A served explanation: learning content, never official text."""

    article_id: uuid.UUID
    language: str
    version: int
    body: ExplanationBody
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)


class UnitExplanationOut(_Response):
    """A served explanation of the Preamble, a Schedule or a Schedule part."""

    unit_id: uuid.UUID
    language: str
    version: int
    body: ExplanationBody
    verification_status: VerificationStatus
    reviewed_at: AwareDatetime | None

    @field_serializer("reviewed_at")
    def _reviewed_at(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_whole_seconds(value)


class SearchHit(_Response):
    target: Crumb
    match: Literal["number", "number_variant", "title", "text"]
    snippet: str | None


class SearchResults(_Response):
    query: str
    hits: list[SearchHit]


class BookmarkOut(_Response):
    content_type: Literal["article", "constitution_node"]
    target: Crumb
    created_at: AwareDatetime

    @field_serializer("created_at")
    def _created_at(self, value: datetime) -> str:
        return _utc_whole_seconds(value)


class OfflinePack(_Response):
    """``GET /constitution/offline``: all served content in one read, for the app's own copy.
    The outline's ``edition`` names what the copy is a copy of."""

    outline: Outline
    articles: list[ArticleReading]
    units: list[UnitDetail]
    explanations: list[ExplanationOut]
    unit_explanations: list[UnitExplanationOut]
