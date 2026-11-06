"""Scenario Engine content review (proposed decision D7) — REQ-REV-005, REQ-CNT-006/009.

**Pending owner approval; applied only to the disposable test database.**

Adds, with no change to any existing value:

- ``content_type`` value ``scenario_rule`` (review records for rules);
- on ``scenario``: ``verification_status`` NOT NULL DEFAULT ``draft``, ``reviewer_id`` → ``user``
  RESTRICT, ``reviewed_at``, ``supersedes_id`` → ``scenario`` RESTRICT;
- on ``scenario_rule``: ``verification_status`` NOT NULL DEFAULT ``draft``, ``reviewer_id`` →
  ``user`` RESTRICT, ``reviewed_at``.

Existing rows become ``draft`` (nothing is analysed until reviewed). **Downgrade** drops these
columns and their data; PostgreSQL cannot drop an enum value, so ``scenario_rule`` remains in
``content_type`` (unused); re-upgrading is safe (``IF NOT EXISTS``).

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_STATUS = postgresql.ENUM(name="verification_status", create_type=False)


def _review(table: str) -> None:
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
    op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'scenario_rule'")
    _review("scenario")
    op.add_column("scenario", sa.Column("supersedes_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_scenario_supersedes_id_scenario"),
        "scenario",
        "scenario",
        ["supersedes_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    _review("scenario_rule")


def downgrade() -> None:
    for table in ("scenario_rule", "scenario"):
        op.drop_constraint(op.f(f"fk_{table}_reviewer_id_user"), table, type_="foreignkey")
    op.drop_constraint(op.f("fk_scenario_supersedes_id_scenario"), "scenario", type_="foreignkey")
    op.drop_column("scenario", "supersedes_id")
    for table in ("scenario_rule", "scenario"):
        for column in ("reviewed_at", "reviewer_id", "verification_status"):
            op.drop_column(table, column)
    # The content_type value cannot be dropped in PostgreSQL; see the module docstring.
