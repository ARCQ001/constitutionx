"""Durable request idempotency and quiz attempt history — spec v3.4, ADR 0014.

Adds ``request_idempotency`` (§9.5 / §10.1) and its ``idempotency_endpoint`` enum, and
the nullable history columns ``quiz_attempt.quiz_version``,
``answer.correct_answer_snapshot`` and ``answer.explanation_snapshot`` (§10.7).
``answer.given_answer`` already exists (0007); v3.4 gives it the ``GivenAnswer``
contract, which needs no DDL. Existing rows keep NULL in every new column.

**Downgrade destroys data.** It drops ``request_idempotency`` — every durable
idempotency record, so a key replayed afterwards is treated as new and its payload
binding is lost — and the three history columns, losing each attempt's graded version
and the correct answers and explanations it was graded against. It does not touch
``answer.given_answer`` values, which 0007's column keeps. Run it only where that loss
is acceptable (REQ-DB-004).

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

ENDPOINT = postgresql.ENUM("progress.events", "quiz.attempts", name="idempotency_endpoint")


def _timestamps() -> list[sa.Column[Any]]:
    return [
        sa.Column(
            name,
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        )
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    ENDPOINT.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "request_idempotency",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "endpoint",
            postgresql.ENUM(name="idempotency_endpoint", create_type=False),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("payload_fingerprint", sa.Text(), nullable=False),
        sa.Column(
            "content_type", postgresql.ENUM(name="content_type", create_type=False), nullable=False
        ),
        sa.Column("content_id", sa.Uuid(), nullable=False),
        sa.Column("quiz_attempt_id", sa.Uuid(), nullable=True),
        sa.Column(
            "progress_status",
            postgresql.ENUM(name="progress_status", create_type=False),
            nullable=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("xp_awarded", sa.Integer(), nullable=False),
        sa.Column("xp_total", sa.Integer(), nullable=False),
        sa.Column("streak_days", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "char_length(idempotency_key) >= 8",
            name=op.f("ck_request_idempotency_key_min_length"),
        ),
        sa.CheckConstraint(
            "char_length(idempotency_key) <= 128",
            name=op.f("ck_request_idempotency_key_max_length"),
        ),
        sa.CheckConstraint(
            "char_length(payload_fingerprint) = 64",
            name=op.f("ck_request_idempotency_fingerprint_digest"),
        ),
        sa.CheckConstraint(
            "xp_awarded >= 0", name=op.f("ck_request_idempotency_xp_awarded_non_negative")
        ),
        sa.CheckConstraint(
            "xp_total >= 0", name=op.f("ck_request_idempotency_xp_total_non_negative")
        ),
        sa.CheckConstraint(
            "streak_days >= 0", name=op.f("ck_request_idempotency_streak_days_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["quiz_attempt_id"],
            ["quiz_attempt.id"],
            name=op.f("fk_request_idempotency_quiz_attempt_id_quiz_attempt"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name=op.f("fk_request_idempotency_user_id_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_request_idempotency")),
        sa.UniqueConstraint(
            "user_id",
            "endpoint",
            "idempotency_key",
            name=op.f("uq_request_idempotency_user_id_endpoint_idempotency_key"),
        ),
    )
    op.add_column("quiz_attempt", sa.Column("quiz_version", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_quiz_attempt_quiz_version_digest"),
        "quiz_attempt",
        "char_length(quiz_version) = 64",
    )
    op.add_column(
        "answer",
        sa.Column(
            "correct_answer_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
    )
    op.add_column("answer", sa.Column("explanation_snapshot", sa.Text(), nullable=True))


def downgrade() -> None:
    # Destroys data: see the module docstring.
    op.drop_column("answer", "explanation_snapshot")
    op.drop_column("answer", "correct_answer_snapshot")
    op.drop_constraint(op.f("ck_quiz_attempt_quiz_version_digest"), "quiz_attempt", "check")
    op.drop_column("quiz_attempt", "quiz_version")
    op.drop_table("request_idempotency")
    ENDPOINT.drop(op.get_bind(), checkfirst=False)
