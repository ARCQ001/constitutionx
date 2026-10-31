"""Constitution Amendment Acts for Learn — migration 0014 (proposed, pending owner approval).

Three tables, all additive; no existing row or column changes. The Acts are a collection of
their own, separate from the 2026 consolidated text (``constitution_node``, ``article``):

- ``amendment_act``: one governed, versioned record per Act and language — number, year and
  title as printed, the enacted text, the Statement of Objects and Reasons kept apart from it,
  the official file it was read from (URL and fingerprint) and how its text was obtained (text
  layer or OCR checked against the page images). ``assent_date`` and ``commencement`` are
  filled only where the file prints them; a Bill's dates are never used for an Act's.
- ``amendment_act_section``: the Act version's numbered sections in printed order, each with
  its own text, fingerprint and pages. Rows belong to one Act version and are never updated; a
  corrected Act is a new version with new sections.
- ``amendment_act_provision``: a section's link to a provision of the Constitution it affects,
  by the inventory's stable key (``article:31A``, ``schedule:ninth``), with the effect and the
  words that show it. Keys, not ids, so a link survives a new version of the provision.

Review status is ``verification_status``, as for every governed record; nothing is served
until it is ``verified``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.constitution import LANGUAGES, _in
from app.db.models.enums import VERIFICATION_STATUS, VerificationStatus

_ACT_ID = "amendment_act.id"
_SECTION_ID = "amendment_act_section.id"
_SHA = "~ '^[0-9a-f]{64}$'"

TEXT_METHODS = ("text_layer", "ocr")
EFFECTS = ("inserted", "substituted", "omitted", "amended", "renumbered", "other")


class AmendmentAct(Record, Base):
    __tablename__ = "amendment_act"

    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )
    number: Mapped[int]
    year: Mapped[int]
    title: Mapped[str]
    long_title: Mapped[str | None]
    language: Mapped[str]
    enacted_text: Mapped[str]
    text_sha256: Mapped[str]
    objects_and_reasons: Mapped[str | None]
    assent_date: Mapped[date | None]
    commencement: Mapped[str | None]
    source_url: Mapped[str]
    file_sha256: Mapped[str]
    file_pages: Mapped[int]
    text_method: Mapped[str]
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_ACT_ID, ondelete="RESTRICT")
    )
    superseded_by_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint(_in("language", LANGUAGES), name="language"),
        CheckConstraint(_in("text_method", TEXT_METHODS), name="text_method"),
        CheckConstraint(f"text_sha256 {_SHA}", name="text_sha256"),
        CheckConstraint(f"file_sha256 {_SHA}", name="file_sha256"),
        CheckConstraint("file_pages >= 1", name="file_pages_positive"),
        Index(
            "uq_amendment_act_current_number",
            "number",
            "language",
            unique=True,
            postgresql_where=text("superseded_by_id IS NULL"),
        ),
    )


class AmendmentActSection(Record, Base):
    __tablename__ = "amendment_act_section"

    act_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_ACT_ID, ondelete="RESTRICT"))
    ordinal: Mapped[int]
    number: Mapped[str]
    heading: Mapped[str | None]
    text: Mapped[str]
    text_sha256: Mapped[str]
    pdf_page_first: Mapped[int]
    pdf_page_last: Mapped[int]

    __table_args__ = (
        UniqueConstraint("act_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="ordinal_positive"),
        CheckConstraint("pdf_page_first >= 1 AND pdf_page_last >= pdf_page_first", name="pages"),
        CheckConstraint(f"text_sha256 {_SHA}", name="text_sha256"),
    )


class AmendmentActProvision(Record, Base):
    __tablename__ = "amendment_act_provision"

    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SECTION_ID, ondelete="RESTRICT"))
    target_key: Mapped[str]
    effect: Mapped[str]
    as_printed: Mapped[str]

    __table_args__ = (
        UniqueConstraint("section_id", "target_key", "effect"),
        CheckConstraint(_in("effect", EFFECTS), name="effect"),
        Index("ix_amendment_act_provision_target_key", "target_key"),
    )
