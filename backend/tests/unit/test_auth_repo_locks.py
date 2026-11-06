"""The row locks the auth repository asks PostgreSQL for — ADR 0011 (D5, D7); §47.1.

Compiled with the PostgreSQL dialect, without a database. A sign-in reads its
account ``FOR KEY SHARE``: that conflicts only with a restoration's
``FOR UPDATE``, never with a deletion request's or another sign-in's
``FOR NO KEY UPDATE``. SQLAlchemy renders ``with_for_update(key_share=True)``
alone as ``FOR NO KEY UPDATE``, so the exact clause is pinned here.
"""

from __future__ import annotations

from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import ClauseElement

from app.repositories.auth_repo import user_by_email


def _sql(statement: ClauseElement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))  # type: ignore[no-untyped-call]


def test_a_sign_in_reads_its_account_for_key_share() -> None:
    sql = _sql(user_by_email("reader@example.test", key_share=True))

    assert sql.rstrip().endswith("FOR KEY SHARE")
    assert "NO KEY UPDATE" not in sql


def test_other_readers_take_no_lock() -> None:
    assert "FOR " not in _sql(user_by_email("reader@example.test"))
