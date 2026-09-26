"""§10.2 — content, provenance and review (8 tables).

Governance (§12, ADR 0010 option B): ``source_id`` and ``verification_status``
are ``NOT NULL`` on authoritative content; ``verification_status`` has no
default, because §10 specifies none. A reference to content or to a source is
``ON DELETE RESTRICT`` — content is superseded, never deleted (REQ-CNT-005,
REQ-ACC-005). ``reviewer_id → user`` is ``RESTRICT`` too (P3-D4); that conflicts
with account purge and is recorded, unresolved, as ADR 0010 C1.

``supersedes_id`` / ``superseded_by_id`` are foreign keys only on
``content_source``, where §10 declares them so; on ``article`` they are plain
UUIDs, exactly as §10 lists them (P3-D10, C7).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import (
    CONTENT_TYPE,
    RELATION_TYPE,
    REVIEW_ACTION,
    SOURCE_TYPE,
    VERIFICATION_STATUS,
    ContentType,
    RelationType,
    ReviewAction,
    SourceType,
    VerificationStatus,
)
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.content import FunctionList, KeyPoints, LimitationList, PowerList

_SOURCE_ID = "content_source.id"
_USER_ID = "user.id"


class ContentSource(Record, Base):
    __tablename__ = "content_source"

    authority: Mapped[str]
    document: Mapped[str]
    source_type: Mapped[SourceType | None] = mapped_column(SOURCE_TYPE)
    version: Mapped[str]
    effective_date: Mapped[date | None]  # nullable: ADR 0010, A5 / C12
    retrieved_at: Mapped[datetime | None]
    checksum: Mapped[str | None]
    licence_note: Mapped[str]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SOURCE_ID, ondelete="RESTRICT")
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SOURCE_ID, ondelete="RESTRICT")
    )

    __table_args__ = (UniqueConstraint("document", "version"),)


class ContentReview(Record, Base):
    """Full review history, append-only (REQ-CNT-006; enforced by services later)."""

    __tablename__ = "content_review"

    content_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    content_id: Mapped[uuid.UUID]
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    action: Mapped[ReviewAction | None] = mapped_column(REVIEW_ACTION)
    notes: Mapped[str | None]


class Article(Record, Base):
    __tablename__ = "article"

    number: Mapped[str]
    part: Mapped[str | None]
    chapter: Mapped[str | None]
    title: Mapped[str | None]
    official_text: Mapped[str | None]
    simplified_explanation: Mapped[str | None]
    key_points: Mapped[KeyPoints | None] = mapped_column(ValidatedJSONB(KeyPoints))
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None]
    superseded_by_id: Mapped[uuid.UUID | None]

    __table_args__ = (
        UniqueConstraint("number", "source_id"),
        Index("ix_article_part", "part"),
        Index("ix_article_number", "number"),
    )


class Case(Record, Base):
    __tablename__ = "case"

    name: Mapped[str | None]
    year: Mapped[int | None]
    issue: Mapped[str | None]
    facts_summary: Mapped[str | None]
    judgment_summary: Mapped[str | None]
    significance: Mapped[str | None]
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]


class Institution(Record, Base):
    __tablename__ = "institution"

    name: Mapped[str | None]
    purpose: Mapped[str | None]
    constitutional_basis: Mapped[str | None]
    powers: Mapped[PowerList | None] = mapped_column(ValidatedJSONB(PowerList))
    functions: Mapped[FunctionList | None] = mapped_column(ValidatedJSONB(FunctionList))
    limitations: Mapped[LimitationList | None] = mapped_column(ValidatedJSONB(LimitationList))
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]


class Concept(Record, Base):
    __tablename__ = "concept"

    name: Mapped[str | None]
    description: Mapped[str | None]
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]


class LearningModule(Record, Base):
    __tablename__ = "learning_module"

    title: Mapped[str | None]
    objective: Mapped[str | None]
    body: Mapped[str | None]
    topic: Mapped[str | None]
    order_index: Mapped[int | None]
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SOURCE_ID, ondelete="RESTRICT"))
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_USER_ID, ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None]


class ContentRelation(Record, Base):
    """The only content-graph mechanism (REQ-DB-005). Endpoints are polymorphic: no FK."""

    __tablename__ = "content_relation"

    from_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    from_id: Mapped[uuid.UUID]
    to_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    to_id: Mapped[uuid.UUID]
    relation_type: Mapped[RelationType] = mapped_column(RELATION_TYPE)

    __table_args__ = (
        # The conventional name would exceed PostgreSQL's 63-character limit.
        UniqueConstraint(
            "from_type",
            "from_id",
            "to_type",
            "to_id",
            "relation_type",
            name="uq_content_relation_edge",
        ),
        Index("ix_content_relation_from_type_from_id", "from_type", "from_id"),
    )


# §10: INDEX (content_type, content_id, created_at DESC)
Index(
    "ix_content_review_content_type_content_id_created_at",
    ContentReview.content_type,
    ContentReview.content_id,
    ContentReview.created_at.desc(),
)
