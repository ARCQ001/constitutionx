"""Responses of the Amendment Act endpoints — migration 0014 (proposed).

Only served Acts appear (verified and not superseded). The enacted text and the Statement of
Objects and Reasons are separate fields; dates appear only where the file prints them.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ActSummary(_Response):
    id: uuid.UUID
    number: int
    year: int
    title: str
    sections: int


class ActSource(_Response):
    authority: str
    url: str
    file_sha256: str
    file_pages: int
    text_method: str


class ProvisionLink(_Response):
    target_key: str
    effect: str
    as_printed: str


class ActSection(_Response):
    id: uuid.UUID
    ordinal: int
    number: str
    heading: str | None
    text: str
    pdf_pages: list[int]
    provisions: list[ProvisionLink]


class ActNeighbour(_Response):
    id: uuid.UUID
    number: int
    title: str


class ActDetail(_Response):
    id: uuid.UUID
    number: int
    year: int
    title: str
    long_title: str | None
    language: str
    enacted_text: str
    text_sha256: str
    objects_and_reasons: str | None
    assent_date: date | None
    commencement: str | None
    source: ActSource
    sections: list[ActSection]
    previous: ActNeighbour | None
    next: ActNeighbour | None


class ActList(_Response):
    acts: list[ActSummary]


class ActHit(_Response):
    act: ActSummary
    match: str
    section_number: str | None
    snippet: str | None


class ActSearchResults(_Response):
    query: str
    hits: list[ActHit]


class ActOfflinePack(_Response):
    acts: list[ActDetail]


class ActBookmarkOut(_Response):
    act: ActSummary
    created_at: datetime
