"""Constitution Amendment Acts for Learn (proposed; owner instruction 2026-10-29).

**Pending owner approval; applied only to the disposable test database.** It depends on 0013.

Adds, with no change to any existing row, column or constraint:

- ``content_type`` values ``amendment_act`` and ``amendment_act_section`` (bookmarks, progress
  and review records can point at an Act or one of its sections);
- table ``amendment_act``: one governed, versioned record per Act and language — number, year,
  title and long title as printed, the enacted text and its fingerprint, the Statement of
  Objects and Reasons kept apart, assent date and commencement only where printed, the official
  file (URL, fingerprint, page count) and how the text was obtained (``text_layer`` | ``ocr``);
  a partial unique index gives each ``(number, language)`` one current version;
- table ``amendment_act_section``: an Act version's numbered sections in printed order, with
  text, fingerprint and pages;
- table ``amendment_act_provision``: a section's links to the provisions it affects, by the
  Constitution inventory's stable key, with the effect and the words that show it.

**Downgrade** drops the three tables and every row in them. Nothing else is touched: the
Constitution, Articles, progress, bookmarks and XP survive. PostgreSQL cannot drop an enum
value, so the two ``content_type`` values remain (unused); re-upgrading is safe (``IF NOT
EXISTS``). A bookmark or progress row that points at an Act or a section would survive a
downgrade as a dangling reference, so the procedure counts them first.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_STATUS = postgresql.ENUM(name="verification_status", create_type=False)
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
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'amendment_act'")
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'amendment_act_section'")

    op.create_table(
        "amendment_act",
        *_record(),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("long_title", sa.Text(), nullable=True),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("enacted_text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.Text(), nullable=False),
        sa.Column("objects_and_reasons", sa.Text(), nullable=True),
        sa.Column("assent_date", sa.Date(), nullable=True),
        sa.Column("commencement", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("file_sha256", sa.Text(), nullable=False),
        sa.Column("file_pages", sa.Integer(), nullable=False),
        sa.Column("text_method", sa.Text(), nullable=False),
        sa.Column("verification_status", _STATUS, nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("number >= 1", name=op.f("ck_amendment_act_number_positive")),
        sa.CheckConstraint(
            "language = ANY (ARRAY['en'::text, 'hi'::text, 'hi-Latn'::text])",
            name=op.f("ck_amendment_act_language"),
        ),  # fmt: skip
        sa.CheckConstraint(
            "text_method = ANY (ARRAY['text_layer'::text, 'ocr'::text])",
            name=op.f("ck_amendment_act_text_method"),
        ),  # fmt: skip
        sa.CheckConstraint(f"text_sha256 {_SHA}", name=op.f("ck_amendment_act_text_sha256")),
        sa.CheckConstraint(f"file_sha256 {_SHA}", name=op.f("ck_amendment_act_file_sha256")),
        sa.CheckConstraint("file_pages >= 1", name=op.f("ck_amendment_act_file_pages_positive")),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["content_source.id"],
            ondelete="RESTRICT",
            name=op.f("fk_amendment_act_source_id_content_source"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["user.id"],
            ondelete="RESTRICT",
            name=op.f("fk_amendment_act_reviewer_id_user"),
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["amendment_act.id"],
            ondelete="RESTRICT",
            name=op.f("fk_amendment_act_supersedes_id_amendment_act"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_amendment_act")),
    )
    op.create_index(
        "uq_amendment_act_current_number",
        "amendment_act",
        ["number", "language"],
        unique=True,
        postgresql_where=sa.text("superseded_by_id IS NULL"),
    )

    op.create_table(
        "amendment_act_section",
        *_record(),
        sa.Column("act_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("number", sa.Text(), nullable=False),
        sa.Column("heading", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.Text(), nullable=False),
        sa.Column("pdf_page_first", sa.Integer(), nullable=False),
        sa.Column("pdf_page_last", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("ordinal >= 1", name=op.f("ck_amendment_act_section_ordinal_positive")),
        sa.CheckConstraint(
            "pdf_page_first >= 1 AND pdf_page_last >= pdf_page_first",
            name=op.f("ck_amendment_act_section_pages"),
        ),  # fmt: skip
        sa.CheckConstraint(
            f"text_sha256 {_SHA}", name=op.f("ck_amendment_act_section_text_sha256")
        ),  # fmt: skip
        sa.ForeignKeyConstraint(
            ["act_id"],
            ["amendment_act.id"],
            ondelete="RESTRICT",
            name=op.f("fk_amendment_act_section_act_id_amendment_act"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_amendment_act_section")),
        sa.UniqueConstraint(
            "act_id", "ordinal", name=op.f("uq_amendment_act_section_act_id_ordinal")
        ),  # fmt: skip
    )

    op.create_table(
        "amendment_act_provision",
        *_record(),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("target_key", sa.Text(), nullable=False),
        sa.Column("effect", sa.Text(), nullable=False),
        sa.Column("as_printed", sa.Text(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "effect = ANY (ARRAY['inserted'::text, 'substituted'::text, 'omitted'::text, "
            "'amended'::text, 'renumbered'::text, 'other'::text])",
            name=op.f("ck_amendment_act_provision_effect"),
        ),
        sa.ForeignKeyConstraint(
            ["section_id"],
            ["amendment_act_section.id"],
            ondelete="RESTRICT",
            name=op.f("fk_amendment_act_provision_section_id_amendment_act_section"),
        ),  # fmt: skip
        sa.PrimaryKeyConstraint("id", name=op.f("pk_amendment_act_provision")),
        sa.UniqueConstraint(
            "section_id",
            "target_key",
            "effect",
            name=op.f("uq_amendment_act_provision_section_id_target_key_effect"),
        ),  # fmt: skip
    )
    op.create_index(op.f("ix_amendment_act_provision_target_key"), "amendment_act_provision",
                    ["target_key"])  # fmt: skip


def downgrade() -> None:
    op.drop_table("amendment_act_provision")
    op.drop_table("amendment_act_section")
    op.drop_index("uq_amendment_act_current_number", table_name="amendment_act")
    op.drop_table("amendment_act")
    # content_type values 'amendment_act' and 'amendment_act_section' remain (see docstring)
