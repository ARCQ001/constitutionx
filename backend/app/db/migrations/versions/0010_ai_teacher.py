"""AI Teacher: threads, messages, user documents and reports — §10.8 (spec v3.5), ADR 0016.

Adds six tables and four enum types, and changes nothing that exists:

- ``ai_thread`` and ``ai_message`` (conversation persistence, with the served answer, the
  prompt version, the retrieved chunk ids, token counts and latency — REQ-COST-005,
  REQ-PLAY-019);
- ``user_document``, ``user_document_page``, ``user_document_chunk`` (a user's PDF, its page
  text states and its chunks; never its bytes — REQ-AIT-002, REQ-VID-002);
- ``ai_report`` (REQ-PLAY-018/019).

Every table cascades from ``user`` (REQ-AIT-001, REQ-ACC-004).

**Downgrade destroys every AI Teacher row** (threads, messages, documents, chunks, reports)
and drops the four enum types; vectors in Chroma are not touched by a migration and must be
removed with the document deletion path first (REQ-DB-004).

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_thread",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_ai_thread_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_thread")),
    )
    op.create_index(op.f("ix_ai_thread_user_id"), "ai_thread", ["user_id"], unique=False)
    op.create_table(
        "user_document",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("uploaded", "processing", "ready", "failed", name="user_document_status"),
            nullable=False,
        ),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("text_pages", sa.Integer(), nullable=True),
        sa.Column("scanned_pages", sa.Integer(), nullable=True),
        sa.Column("ocr_pages", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=True),
        sa.Column("retain_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_user_document_sha256_hex")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_user_document_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_document")),
        sa.UniqueConstraint("user_id", "sha256", name=op.f("uq_user_document_user_id_sha256")),
    )
    op.create_index(op.f("ix_user_document_user_id"), "user_document", ["user_id"], unique=False)
    op.create_table(
        "ai_message",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Enum("user", "assistant", name="ai_message_role"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "outcome",
            sa.Enum(
                "answered",
                "insufficient_evidence",
                "clarification",
                "failed",
                name="ai_message_outcome",
            ),
            nullable=True,
        ),
        sa.Column("answer", postgresql.JSONB(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("retrieved_chunk_ids", postgresql.JSONB(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["ai_thread.id"],
            name=op.f("fk_ai_message_thread_id_ai_thread"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_ai_message_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_message")),
    )
    op.create_index(op.f("ix_ai_message_thread_id"), "ai_message", ["thread_id"], unique=False)
    op.create_table(
        "user_document_chunk",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("chunk_id", sa.Text(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_from", sa.Integer(), nullable=False),
        sa.Column("page_to", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["user_document.id"],
            name=op.f("fk_user_document_chunk_document_id_user_document"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name=op.f("fk_user_document_chunk_user_id_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_document_chunk")),
        sa.UniqueConstraint("chunk_id", name=op.f("uq_user_document_chunk_chunk_id")),
    )
    op.create_index(
        op.f("ix_user_document_chunk_document_id"),
        "user_document_chunk",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_document_chunk_user_id"), "user_document_chunk", ["user_id"], unique=False
    )
    op.create_table(
        "user_document_page",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column(
            "text_status",
            sa.Enum("text", "scanned", "empty", "ocr", name="page_text_status"),
            nullable=False,
        ),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["user_document.id"],
            name=op.f("fk_user_document_page_document_id_user_document"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_document_page")),
        sa.UniqueConstraint(
            "document_id", "page_number", name=op.f("uq_user_document_page_document_id_page_number")
        ),
    )
    op.create_table(
        "ai_report",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("chunk_ids", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["ai_message.id"],
            name=op.f("fk_ai_report_message_id_ai_message"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["user.id"], name=op.f("fk_ai_report_user_id_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_report")),
    )


def downgrade() -> None:
    op.drop_table("ai_report")
    op.drop_table("user_document_page")
    op.drop_index(op.f("ix_user_document_chunk_user_id"), table_name="user_document_chunk")
    op.drop_index(op.f("ix_user_document_chunk_document_id"), table_name="user_document_chunk")
    op.drop_table("user_document_chunk")
    op.drop_index(op.f("ix_ai_message_thread_id"), table_name="ai_message")
    op.drop_table("ai_message")
    op.drop_index(op.f("ix_user_document_user_id"), table_name="user_document")
    op.drop_table("user_document")
    op.drop_index(op.f("ix_ai_thread_user_id"), table_name="ai_thread")
    op.drop_table("ai_thread")
    for name in (
        "page_text_status",
        "ai_message_outcome",
        "ai_message_role",
        "user_document_status",
    ):
        postgresql.ENUM(name=name).drop(op.get_bind(), checkfirst=False)
