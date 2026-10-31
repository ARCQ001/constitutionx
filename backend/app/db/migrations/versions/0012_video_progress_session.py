"""Server-verifiable ordering of video progress reports (proposed; owner instruction 2026-10-19).

**Pending owner approval; applied only to the disposable test database.**

Adds two nullable columns to ``video_progress`` and changes no existing value:

- ``last_session_at`` TIMESTAMPTZ — server time at which the playback session of the last
  applied report was issued (from the server-signed playback-session token);
- ``last_report_seq`` INTEGER — that report's sequence number within its session.

A report applies only if ``(session issued at, seq)`` is greater than the stored pair; an equal
or smaller pair (a retry, a late replay, an older session) changes nothing. Existing rows have
NULL in both, so their next report applies. **Downgrade** drops the two columns; only ordering
metadata is lost (no position, watched time or completion), and the app falls back to the
previous timestamp ordering while ``VIDEO_PROGRESS_SESSIONS`` is off.

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "video_progress", sa.Column("last_session_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("video_progress", sa.Column("last_report_seq", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("video_progress", "last_report_seq")
    op.drop_column("video_progress", "last_session_at")
