"""JSONB contracts for the whole-Constitution Learn tables (migration 0013, ADR 0019).

``SourcePages`` and ``SourceNotes`` carry the extraction's provenance beside a text, never in
it: PDF pages (primary), the page numbers the PDF actually prints on those pages, notes no
marker points to, sub-headings printed as omitted, markers whose note the source does not
print, and why a unit still needs comparing with the page image. ``ExplanationBody`` is the
learning content written for an Article — explanation, never official text.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, Literal

from app.schemas.jsonb.base import JsonbModel


class SourcePages(JsonbModel):
    """``pdf``: first and last PDF page. ``printed_on_page``: PDF page → the number the page
    itself prints, only for pages that print one (never a derived number)."""

    pdf: list[int]
    printed_on_page: dict[str, int]


class LayoutIndents(JsonbModel):
    """One indent level per paragraph (or printed line, for ``layout = 'lines'``)."""

    levels: list[int]


class HeadingNote(JsonbModel):
    pdf_page: int
    printed: str
    note: str


class PageNote(JsonbModel):
    pdf_page: int
    label: str
    note: str


class OrphanMarker(JsonbModel):
    pdf_page: int
    label: str


class OmissionEvidence(JsonbModel):
    contents_pdf_page: int
    note_in: str
    note: str


class GapWitness(JsonbModel):
    """Another official publication that prints the words the approved edition leaves out."""

    publication: str
    edition: str
    sha256: str
    pdf_page: int
    url: str
    text: str


class SourceGap(JsonbModel):
    """Words the approved edition omits (both its uploads), kept out of the official text.
    ``status`` was ``proposed_correction_awaiting_review`` until the owner decided; it is
    ``kept_as_printed`` once the owner keeps the text exactly as printed (Article 320(3), owner
    decision D2 of 28 Oct 2026). The old value stays valid for rows stored before that."""

    pdf_pages: list[int]
    printed_before: str
    printed_after: str
    witnesses: list[GapWitness]
    status: Literal["proposed_correction_awaiting_review", "kept_as_printed"]
    note: str


class SourceNotes(JsonbModel):
    omitted_headings: list[HeadingNote]
    unanchored_notes: list[PageNote]
    orphan_markers: list[OrphanMarker]
    omission_evidence: OmissionEvidence | None
    visual_check: list[str]
    source_gaps: list[SourceGap]


# --- structured reading layout (oaths, tables, lists) -------------------------------------


class TextSegment(JsonbModel):
    text: str


class ChoiceSegment(JsonbModel):
    """Alternatives the page prints stacked; the reader says one ("swear in the name of God"
    over "solemnly affirm")."""

    choices: list[str]


class HeadingBlock(JsonbModel):
    type: Literal["heading"]
    text: str


class ParagraphBlock(JsonbModel):
    type: Literal["paragraph"]
    segments: list[TextSegment | ChoiceSegment]
    indent: int


class TableRow(JsonbModel):
    """``row`` (cells by column), ``group`` (a caption across the table, one cell) or
    ``total``. ``pdf_page`` is where the row begins; ``repeated_header`` is the column header
    the page repeats above a row that continues the table on a new page."""

    kind: Literal["row", "group", "total"]
    cells: list[str]
    pdf_page: int
    repeated_header: str | None


class TableBlock(JsonbModel):
    type: Literal["table"]
    columns: list[str]
    rows: list[TableRow]


class Structure(JsonbModel):
    """A unit's reading layout. Its words are exactly the official text's words (checked when
    built); ``corrections`` lists every place it puts a word with the row it belongs to rather
    than where the page prints it, with the evidence."""

    blocks: list[HeadingBlock | ParagraphBlock | TableBlock]
    corrections: list[str]


LAYOUT_APPROVAL_MARK = "layout structure_sha256="


def structure_sha256(structure: Mapping[str, Any]) -> str:
    """The fingerprint a layout review binds to: canonical JSON of the structure as stored.
    A ``content_review`` approval whose notes carry ``LAYOUT_APPROVAL_MARK`` + this value is
    what lets the API serve that exact layout (ADR 0019, decision 11)."""
    canonical = json.dumps(structure, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ExplanationConnection(JsonbModel):
    """A link to another provision, by its inventory key (``article:21A``, ``schedule:tenth``)."""

    ref: str
    why: str


class ExplanationSection(JsonbModel):
    heading: str
    explanation: str


class ExplanationBody(JsonbModel):
    """``article_explanation.body`` — the parts every explanation has (Learn requirement 6).

    ``example`` is a hypothetical, labelled as such where it is shown; ``None`` where an
    example would not help (a definition, an omitted Article).
    """

    goal: str
    explanation: str
    who: list[str]
    conditions: list[str]
    example: str | None
    connections: list[ExplanationConnection]
    recap: str
    # Long units (a Schedule) explain their major sections separately. Absent from Article
    # explanations, and then left out of the fingerprint, so theirs are unchanged.
    sections: list[ExplanationSection] | None = None


class Language(JsonbModel):
    """Not stored: the allowed ``article_explanation.language`` values, for validators."""

    code: Literal["en", "hi", "hi-Latn"]
