"""The whole Constitution for Learn — migration 0013, ADR 0019 (proposed).

Three tables, all additive; no existing row or column changes:

- ``constitution_node``: the Preamble, Parts, Chapters, sub-headings, Schedules, Schedule
  parts and Appendices, each a governed, versioned record with its official text (where it has
  any), its printed order and its source pages. ``key`` is the inventory's stable key
  (``part:III``, ``schedule:seventh``); a corrected version is a new row with the same key
  that supersedes the old one.
- ``article_source_detail``: one row per ``article`` row, inserted once, never updated — the
  Article's printed order, legal status as printed, contents and body titles, layout indents,
  pages and notes. Verified ``article`` rows are never touched (REQ-CNT-004/005); their
  progress and bookmarks keep pointing at the same ids.
- ``article_explanation``: the learning content for an Article *version* (``article_id``),
  in versions of its own, each reviewed before it is served (REQ-CNT-002/003).

``legal_status`` records only what the edition prints (``omitted`` | ``text_printed``); it is
not a claim that a provision operates today. Review status is ``verification_status``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import VERIFICATION_STATUS, VerificationStatus
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.constitution import (
    ExplanationBody,
    LayoutIndents,
    SourceNotes,
    SourcePages,
    Structure,
)

_SOURCE_ID = "content_source.id"
_USER_ID = "user.id"
_NODE_ID = "constitution_node.id"

NODE_KINDS = ("preamble", "part", "chapter", "subheading", "schedule", "schedule_part", "appendix")
LEGAL_STATUSES = ("omitted", "text_printed")
LAYOUTS = ("paragraphs", "lines", "structured")
LANGUAGES = ("en", "hi", "hi-Latn")


def _in(column: str, values: tuple[str, ...]) -> str:
    """A value-list check in PostgreSQL's own rendering, so the live schema matches it."""
    return f"{column} = ANY (ARRAY[{', '.join(repr(v) + '::text' for v in values)}])"


class ConstitutionNode(Record, Base):
    __tablename__ = "constitution_node"

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    key: Mapped[str]
    kind: Mapped[str]
    ident: Mapped[str]
    title: Mapped[str | None]
    contents_title: Mapped[str | None]
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_NODE_ID, ondelete="RESTRICT"))
    order_index: Mapped[int]
    legal_status: Mapped[str]
    official_text: Mapped[str | None]
    layout: Mapped[str]
    indents: Mapped[LayoutIndents | None] = mapped_column(ValidatedJSONB(LayoutIndents))
    structure: Mapped[Structure | None] = mapped_column(ValidatedJSONB(Structure))
    source_pages: Mapped[SourcePages] = mapped_column(ValidatedJSONB(SourcePages))
    notes: Mapped[SourceNotes] = mapped_column(ValidatedJSONB(SourceNotes))
    text_sha256: Mapped[str]
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_NODE_ID, ondelete="RESTRICT")
    )
    superseded_by_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        CheckConstraint(_in("kind", NODE_KINDS), name="kind"),
        CheckConstraint(_in("legal_status", LEGAL_STATUSES), name="legal_status"),
        CheckConstraint(_in("layout", LAYOUTS), name="layout"),
        CheckConstraint("text_sha256 ~ '^[0-9a-f]{64}$'", name="text_sha256"),
        Index(
            "uq_constitution_node_current_key",
            "source_id",
            "key",
            unique=True,
            postgresql_where=text("superseded_by_id IS NULL"),
        ),
        Index("ix_constitution_node_parent_id", "parent_id"),
    )


class ArticleSourceDetail(Record, Base):
    __tablename__ = "article_source_detail"

    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("article.id", ondelete="RESTRICT"), unique=True
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_NODE_ID, ondelete="RESTRICT"))
    order_index: Mapped[int]
    legal_status: Mapped[str]
    contents_title: Mapped[str | None]
    body_title: Mapped[str | None]
    layout: Mapped[str]
    indents: Mapped[LayoutIndents | None] = mapped_column(ValidatedJSONB(LayoutIndents))
    structure: Mapped[Structure | None] = mapped_column(ValidatedJSONB(Structure))
    source_pages: Mapped[SourcePages] = mapped_column(ValidatedJSONB(SourcePages))
    notes: Mapped[SourceNotes] = mapped_column(ValidatedJSONB(SourceNotes))
    text_sha256: Mapped[str]
    extractor_version: Mapped[str]

    __table_args__ = (
        CheckConstraint(_in("legal_status", LEGAL_STATUSES), name="legal_status"),
        CheckConstraint(_in("layout", LAYOUTS), name="layout"),
        CheckConstraint("text_sha256 ~ '^[0-9a-f]{64}$'", name="text_sha256"),
        Index("ix_article_source_detail_order_index", "order_index"),
    )


class ArticleExplanation(Record, Base):
    __tablename__ = "article_explanation"

    article_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("article.id", ondelete="RESTRICT"))
    language: Mapped[str]
    version: Mapped[int]
    body: Mapped[ExplanationBody] = mapped_column(ValidatedJSONB(ExplanationBody))
    body_sha256: Mapped[str]
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("article_explanation.id", ondelete="RESTRICT")
    )
    superseded_by_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        UniqueConstraint("article_id", "language", "version"),
        CheckConstraint(_in("language", LANGUAGES), name="language"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("body_sha256 ~ '^[0-9a-f]{64}$'", name="body_sha256"),
        Index("ix_article_explanation_article_id", "article_id"),
    )


class ConstitutionNodeExplanation(Record, Base):
    """Learning content for the Preamble, a Schedule or a Schedule part, versioned and reviewed
    like ``article_explanation`` (owner instruction 2026-10-28)."""

    __tablename__ = "constitution_node_explanation"

    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_NODE_ID, ondelete="RESTRICT"))
    language: Mapped[str]
    version: Mapped[int]
    body: Mapped[ExplanationBody] = mapped_column(ValidatedJSONB(ExplanationBody))
    body_sha256: Mapped[str]
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("constitution_node_explanation.id", ondelete="RESTRICT")
    )
    superseded_by_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        UniqueConstraint("node_id", "language", "version"),
        CheckConstraint(_in("language", LANGUAGES), name="language"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("body_sha256 ~ '^[0-9a-f]{64}$'", name="body_sha256"),
        Index("ix_constitution_node_explanation_node_id", "node_id"),
    )
