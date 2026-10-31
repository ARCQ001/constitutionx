"""The whole Constitution for Learn (proposed; ADR 0019; owner instruction 2026-10-25).

**Pending owner approval; applied only to the disposable test database.** It depends on 0012,
which is itself pending, so the demo database needs both approvals.

Adds, with no change to any existing row, column or constraint:

- ``content_type`` values ``constitution_node``, ``article_explanation`` and
  ``node_explanation`` (bookmarks, progress and review records can point at a Schedule, the
  Preamble or an explanation);
- table ``constitution_node``: the Preamble, Parts, Chapters, sub-headings, Schedules,
  Schedule parts and Appendices — official text where the unit has any, printed order, legal
  status as printed, source pages and notes, governance columns, and a partial unique index
  so each ``(source_id, key)`` has one current (unsuperseded) version;
- table ``article_source_detail``: one insert-only row per ``article`` row (order, legal status
  as printed, contents and body titles, layout, pages, notes) — verified Article rows are
  never updated and keep their ids, so bookmarks and progress are untouched;
- table ``article_explanation``: versioned learning content per Article version, reviewed
  before it is served;
- table ``constitution_node_explanation``: the same for the Preamble, Schedules and Schedule
  parts (owner instruction 2026-10-28).

``constitution_node`` and ``article_source_detail`` carry ``structure`` (JSONB, nullable): the
reading layout of the units printed as oaths with stacked alternatives, tables or lists
(``layout = 'structured'``), beside the unchanged official text.

**Downgrade** drops the four tables and every row in them (nodes, details, explanations and
their review state). Nothing else is touched: Articles, progress, bookmarks and XP survive.
PostgreSQL cannot drop an enum value, so the three ``content_type`` values remain (unused);
re-upgrading is safe (``IF NOT EXISTS``). A bookmark or progress row that points at a node or
an explanation would survive a downgrade as a dangling reference, which is why the procedure
in ``docs/content-review/learn/decision-packet-0013.md`` counts them first.

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

_STATUS = postgresql.ENUM(name="verification_status", create_type=False)
_JSONB = postgresql.JSONB(astext_type=sa.Text())
_SHA = "~ '^[0-9a-f]{64}$'"


def _record() -> list[sa.Column[Any]]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
    ]


def _timestamps() -> list[sa.Column[Any]]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),  # fmt: skip
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),  # fmt: skip
    ]


def upgrade() -> None:
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'constitution_node'")
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'article_explanation'")
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'node_explanation'")

    op.create_table(
        "constitution_node",
        *_record(),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ident", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("contents_title", sa.Text(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("legal_status", sa.Text(), nullable=False),
        sa.Column("official_text", sa.Text(), nullable=True),
        sa.Column("layout", sa.Text(), nullable=False),
        sa.Column("indents", _JSONB, nullable=True),
        sa.Column("structure", _JSONB, nullable=True),
        sa.Column("source_pages", _JSONB, nullable=False),
        sa.Column("notes", _JSONB, nullable=False),
        sa.Column("text_sha256", sa.Text(), nullable=False),
        sa.Column("verification_status", _STATUS, nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "kind = ANY (ARRAY['preamble'::text, 'part'::text, 'chapter'::text, "
            "'subheading'::text, 'schedule'::text, 'schedule_part'::text, 'appendix'::text])",
            name=op.f("ck_constitution_node_kind"),
        ),
        sa.CheckConstraint(
            "legal_status = ANY (ARRAY['omitted'::text, 'text_printed'::text])",
            name=op.f("ck_constitution_node_legal_status"),
        ),  # fmt: skip
        sa.CheckConstraint(
            "layout = ANY (ARRAY['paragraphs'::text, 'lines'::text, 'structured'::text])",
            name=op.f("ck_constitution_node_layout"),
        ),  # fmt: skip
        sa.CheckConstraint(f"text_sha256 {_SHA}", name=op.f("ck_constitution_node_text_sha256")),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["content_source.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_source_id_content_source"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["constitution_node.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_parent_id_constitution_node"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["user.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_reviewer_id_user"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["constitution_node.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_supersedes_id_constitution_node"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_constitution_node")),
    )
    op.create_index(
        "uq_constitution_node_current_key",
        "constitution_node",
        ["source_id", "key"],
        unique=True,
        postgresql_where=sa.text("superseded_by_id IS NULL"),
    )
    op.create_index(op.f("ix_constitution_node_parent_id"), "constitution_node", ["parent_id"])

    op.create_table(
        "article_source_detail",
        *_record(),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("node_id", sa.Uuid(), nullable=True),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("legal_status", sa.Text(), nullable=False),
        sa.Column("contents_title", sa.Text(), nullable=True),
        sa.Column("body_title", sa.Text(), nullable=True),
        sa.Column("layout", sa.Text(), nullable=False),
        sa.Column("indents", _JSONB, nullable=True),
        sa.Column("structure", _JSONB, nullable=True),
        sa.Column("source_pages", _JSONB, nullable=False),
        sa.Column("notes", _JSONB, nullable=False),
        sa.Column("text_sha256", sa.Text(), nullable=False),
        sa.Column("extractor_version", sa.Text(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "legal_status = ANY (ARRAY['omitted'::text, 'text_printed'::text])",
            name=op.f("ck_article_source_detail_legal_status"),
        ),  # fmt: skip
        sa.CheckConstraint(
            "layout = ANY (ARRAY['paragraphs'::text, 'lines'::text, 'structured'::text])",
            name=op.f("ck_article_source_detail_layout"),
        ),  # fmt: skip
        sa.CheckConstraint(
            f"text_sha256 {_SHA}", name=op.f("ck_article_source_detail_text_sha256")
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["article.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_source_detail_article_id_article"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["node_id"],
            ["constitution_node.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_source_detail_node_id_constitution_node"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_source_detail")),
        sa.UniqueConstraint("article_id", name=op.f("uq_article_source_detail_article_id")),
    )
    op.create_index(op.f("ix_article_source_detail_order_index"), "article_source_detail",
                    ["order_index"])  # fmt: skip

    op.create_table(
        "article_explanation",
        *_record(),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("body", _JSONB, nullable=False),
        sa.Column("body_sha256", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("verification_status", _STATUS, nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            name=op.f("ck_article_explanation_language"),
        ),  # fmt: skip
        sa.CheckConstraint("version >= 1", name=op.f("ck_article_explanation_version_positive")),
        sa.CheckConstraint(
            f"body_sha256 {_SHA}", name=op.f("ck_article_explanation_body_sha256")
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["article.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_explanation_article_id_article"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["content_source.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_explanation_source_id_content_source"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["user.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_explanation_reviewer_id_user"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["article_explanation.id"],
            ondelete="RESTRICT",
            name=op.f("fk_article_explanation_supersedes_id_article_explanation"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_explanation")),
        sa.UniqueConstraint(
            "article_id",
            "language",
            "version",
            name=op.f("uq_article_explanation_article_id_language_version"),
        ),  # fmt: skip
    )
    op.create_index(op.f("ix_article_explanation_article_id"), "article_explanation",
                    ["article_id"])  # fmt: skip

    op.create_table(
        "constitution_node_explanation",
        *_record(),
        sa.Column("node_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("body", _JSONB, nullable=False),
        sa.Column("body_sha256", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("verification_status", _STATUS, nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            name=op.f("ck_constitution_node_explanation_language"),
        ),  # fmt: skip
        sa.CheckConstraint(
            "version >= 1", name=op.f("ck_constitution_node_explanation_version_positive")
        ),  # fmt: skip
        sa.CheckConstraint(
            f"body_sha256 {_SHA}", name=op.f("ck_constitution_node_explanation_body_sha256")
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["node_id"],
            ["constitution_node.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_explanation_node_id_constitution_node"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["content_source.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_explanation_source_id_content_source"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["user.id"],
            ondelete="RESTRICT",
            name=op.f("fk_constitution_node_explanation_reviewer_id_user"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["constitution_node_explanation.id"],
            ondelete="RESTRICT",
            name=op.f(
                "fk_constitution_node_explanation_supersedes_id_constitution_node_explanation"
            ),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_constitution_node_explanation")),
        sa.UniqueConstraint(
            "node_id",
            "language",
            "version",
            name=op.f("uq_constitution_node_explanation_node_id_language_version"),
        ),  # fmt: skip
    )
    op.create_index(op.f("ix_constitution_node_explanation_node_id"),
                    "constitution_node_explanation", ["node_id"])  # fmt: skip


def downgrade() -> None:
    op.drop_table("constitution_node_explanation")
    op.drop_table("article_explanation")
    op.drop_table("article_source_detail")
    op.drop_index("uq_constitution_node_current_key", table_name="constitution_node")
    op.drop_table("constitution_node")
    # content_type values 'constitution_node', 'article_explanation' and 'node_explanation'
    # remain (see docstring)
