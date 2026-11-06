"""Role Play content review, versioning and decision history — ADR 0015, §10.6, §9.5.

Adds, with no change to any existing value:

- ``content_type`` values ``role`` and ``role_play_scenario``, so a review of either is
  recorded in ``content_review`` (REQ-CNT-006, REQ-REV-005);
- ``idempotency_endpoint`` value ``role_play.decisions`` (§9.5: a role-play decision is a
  retryable state change);
- review columns on ``role`` and ``role_play_scenario`` (``verification_status`` NOT NULL,
  default ``draft``; ``reviewer_id`` → ``user`` RESTRICT; ``reviewed_at``), and on
  ``role_play_scenario`` a ``version`` (NOT NULL, default ``'1'``) and ``supersedes_id``
  (→ ``role_play_scenario`` RESTRICT), UNIQUE (``role_id``, ``title``, ``version``). Only a
  verified scenario of a verified role is served; a correction is a new version, never an
  edit of reviewed rows;
- decision history on ``role_play_step``: ``explanation_snapshot``, ``consequence_snapshot``,
  ``citations_snapshot`` (JSONB → ``CitationList``) and ``rubric_version``, so a step stays
  readable whatever later happens to its content (the 0008 precedent for quiz answers);
- ``request_idempotency.role_play_step_id`` (→ ``role_play_step`` CASCADE), the step a
  durable record replays.

Existing rows: roles and scenarios become ``draft`` (nothing is served until reviewed);
scenarios get version ``'1'``; existing steps keep NULL snapshots.

**Downgrade destroys data and cannot remove enum values.** It drops every column above —
reviews' status/reviewer/time on roles and scenarios, scenario versions and supersession
links, step snapshots, and the replay link of durable records. PostgreSQL cannot drop a
value from an enum type, so ``role``, ``role_play_scenario`` and ``role_play.decisions``
remain in their types after a downgrade (unused); re-upgrading is safe (``IF NOT EXISTS``).
Run it only where that loss is acceptable (REQ-DB-004).

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_STATUS = postgresql.ENUM(name="verification_status", create_type=False)


def _review_columns(table: str) -> None:
    op.add_column(
        table,
        sa.Column(
            "verification_status",
            _STATUS,
            server_default=sa.text("'draft'::verification_status"),
            nullable=False,
        ),
    )
    op.add_column(table, sa.Column("reviewer_id", sa.Uuid(), nullable=True))
    op.add_column(table, sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        op.f(f"fk_{table}_reviewer_id_user"),
        table,
        "user",
        ["reviewer_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'role'")
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'role_play_scenario'")
    op.execute("ALTER TYPE idempotency_endpoint ADD VALUE IF NOT EXISTS 'role_play.decisions'")

    _review_columns("role")
    _review_columns("role_play_scenario")
    op.add_column(
        "role_play_scenario",
        sa.Column("version", sa.Text(), server_default=sa.text("'1'"), nullable=False),
    )
    op.add_column("role_play_scenario", sa.Column("supersedes_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_role_play_scenario_supersedes_id_role_play_scenario"),
        "role_play_scenario",
        "role_play_scenario",
        ["supersedes_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        op.f("uq_role_play_scenario_role_id_title_version"),
        "role_play_scenario",
        ["role_id", "title", "version"],
    )

    for column in ("explanation_snapshot", "consequence_snapshot", "rubric_version"):
        op.add_column("role_play_step", sa.Column(column, sa.Text(), nullable=True))
    op.add_column(
        "role_play_step",
        sa.Column("citations_snapshot", postgresql.JSONB(), nullable=True),
    )

    op.add_column("request_idempotency", sa.Column("role_play_step_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_request_idempotency_role_play_step_id_role_play_step"),
        "request_idempotency",
        "role_play_step",
        ["role_play_step_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_request_idempotency_role_play_step_id_role_play_step"),
        "request_idempotency",
        type_="foreignkey",
    )
    op.drop_column("request_idempotency", "role_play_step_id")
    for column in (
        "citations_snapshot",
        "rubric_version",
        "consequence_snapshot",
        "explanation_snapshot",
    ):
        op.drop_column("role_play_step", column)
    op.drop_constraint(
        op.f("uq_role_play_scenario_role_id_title_version"), "role_play_scenario", type_="unique"
    )
    op.drop_constraint(
        op.f("fk_role_play_scenario_supersedes_id_role_play_scenario"),
        "role_play_scenario",
        type_="foreignkey",
    )
    op.drop_column("role_play_scenario", "supersedes_id")
    op.drop_column("role_play_scenario", "version")
    for table in ("role_play_scenario", "role"):
        op.drop_constraint(op.f(f"fk_{table}_reviewer_id_user"), table, type_="foreignkey")
        for column in ("reviewed_at", "reviewer_id", "verification_status"):
            op.drop_column(table, column)
    # Enum values cannot be dropped in PostgreSQL; see the module docstring.
