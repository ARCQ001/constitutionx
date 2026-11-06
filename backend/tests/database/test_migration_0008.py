"""Migration 0008 with legacy data — spec v3.4, ADR 0014, REQ-DB-004.

Synthetic rows written at 0007 survive the upgrade with NULL in every new column; the
new table and columns take data; the downgrade drops exactly that data (documented as
destructive in the revision) and leaves the 0007 rows; the re-upgrade restores the
empty structure. Raw SQL throughout, because the ORM models describe 0008. Every row is
synthetic and removed afterwards; the database is left at ``head``.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.database.conftest import alembic_config

USER, QUIZ, QUESTION, ATTEMPT = (uuid.uuid4() for _ in range(4))


def _run(url: SecretStr, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def go() -> list[dict[str, Any]]:
        engine = create_async_engine(url.get_secret_value(), poolclass=NullPool)
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(sql), params)
                return [dict(r._mapping) for r in result] if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(go())


def _columns(url: SecretStr, table: str) -> set[str]:
    rows = _run(
        url,
        "SELECT column_name FROM information_schema.columns WHERE table_name = :t",
        t=table,
    )
    return {r["column_name"] for r in rows}


def _tables(url: SecretStr) -> set[str]:
    rows = _run(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {r["tablename"] for r in rows}


def _write_legacy(url: SecretStr) -> None:
    """A user, a quiz with one question, and an attempt with one answer, as 0007 held them."""
    _run(
        url,
        "INSERT INTO \"user\" (id, email, password_hash) VALUES (:u, :e, 'fixture-hash')",
        u=USER,
        e=f"legacy-{USER.hex[:8]}@example.test",
    )
    _run(
        url, "INSERT INTO quiz (id, title, status) VALUES (:q, 'Fixture quiz', 'published')", q=QUIZ
    )
    _run(
        url,
        "INSERT INTO question (id, quiz_id, question_type, correct_answer, explanation, "
        "verification_status) VALUES (:id, :q, 'true_false', '{\"boolean\": true}', "
        "'Fixture explanation', 'draft')",
        id=QUESTION,
        q=QUIZ,
    )
    _run(
        url,
        "INSERT INTO quiz_attempt (id, user_id, quiz_id, score, total, correct, submitted_at, "
        "idempotency_key) VALUES (:a, :u, :q, 100.00, 1, 1, now(), 'legacy-key-0001')",
        a=ATTEMPT,
        u=USER,
        q=QUIZ,
    )
    _run(
        url,
        "INSERT INTO answer (attempt_id, question_id, is_correct) VALUES (:a, :q, true)",
        a=ATTEMPT,
        q=QUESTION,
    )


def _legacy_intact(url: SecretStr) -> None:
    (attempt,) = _run(
        url, "SELECT score, total, correct FROM quiz_attempt WHERE id = :a", a=ATTEMPT
    )
    assert (float(attempt["score"]), attempt["total"], attempt["correct"]) == (100.0, 1, 1)
    (answer,) = _run(
        url, "SELECT is_correct, given_answer FROM answer WHERE attempt_id = :a", a=ATTEMPT
    )
    assert (answer["is_correct"], answer["given_answer"]) == (True, None)


def _remove_legacy(url: SecretStr) -> None:
    _run(url, "DELETE FROM quiz_attempt WHERE id = :a", a=ATTEMPT)  # answers cascade
    _run(url, "DELETE FROM question WHERE id = :q", q=QUESTION)
    _run(url, "DELETE FROM quiz WHERE id = :q", q=QUIZ)
    _run(url, 'DELETE FROM "user" WHERE id = :u', u=USER)  # its records cascade


@pytest.fixture
def at_0007(migrated_url: SecretStr) -> Any:
    config = alembic_config(migrated_url)
    command.downgrade(config, "0007")
    try:
        _write_legacy(migrated_url)
        yield migrated_url
    finally:
        command.upgrade(config, "head")
        _remove_legacy(migrated_url)


def test_legacy_rows_survive_0008_with_null_history(at_0007: SecretStr) -> None:
    url = at_0007
    assert "request_idempotency" not in _tables(url)

    command.upgrade(alembic_config(url), "0008")

    _legacy_intact(url)
    (attempt,) = _run(url, "SELECT quiz_version FROM quiz_attempt WHERE id = :a", a=ATTEMPT)
    assert attempt["quiz_version"] is None
    (answer,) = _run(
        url,
        "SELECT correct_answer_snapshot, explanation_snapshot FROM answer WHERE attempt_id = :a",
        a=ATTEMPT,
    )
    assert answer == {"correct_answer_snapshot": None, "explanation_snapshot": None}
    assert _run(url, "SELECT count(*) AS n FROM request_idempotency") == [{"n": 0}]


def test_downgrade_drops_only_0008_data_and_reupgrade_restores_the_structure(
    at_0007: SecretStr,
) -> None:
    url, config = at_0007, alembic_config(at_0007)
    command.upgrade(config, "0008")
    _run(
        url,
        "INSERT INTO request_idempotency (user_id, endpoint, idempotency_key, "
        "payload_fingerprint, content_type, content_id, quiz_attempt_id, xp_awarded, xp_total, "
        "streak_days) VALUES (:u, 'quiz.attempts', 'legacy-key-0001', :fp, 'quiz', :q, :a, "
        "12, 12, 1)",
        u=USER,
        fp="a" * 64,
        q=QUIZ,
        a=ATTEMPT,
    )
    _run(
        url,
        "UPDATE answer SET explanation_snapshot = 'Fixture snapshot' WHERE attempt_id = :a",
        a=ATTEMPT,
    )

    command.downgrade(config, "0007")

    assert "request_idempotency" not in _tables(url)  # every durable record is gone
    assert "quiz_version" not in _columns(url, "quiz_attempt")
    assert {"correct_answer_snapshot", "explanation_snapshot"}.isdisjoint(_columns(url, "answer"))
    _legacy_intact(url)

    command.upgrade(config, "head")

    assert _run(url, "SELECT count(*) AS n FROM request_idempotency") == [{"n": 0}]
    (answer,) = _run(
        url, "SELECT explanation_snapshot FROM answer WHERE attempt_id = :a", a=ATTEMPT
    )
    assert answer["explanation_snapshot"] is None  # the snapshot was lost, not restored
    _legacy_intact(url)


def test_the_new_constraints_hold(at_0007: SecretStr) -> None:
    url = at_0007
    command.upgrade(alembic_config(url), "0008")
    insert = (
        "INSERT INTO request_idempotency (user_id, endpoint, idempotency_key, "
        "payload_fingerprint, content_type, content_id, xp_awarded, xp_total, streak_days) "
        "VALUES (:u, 'progress.events', :k, :fp, 'article', :c, :xp, 0, 0)"
    )
    good = {"u": USER, "k": "key-00000001", "fp": "b" * 64, "c": uuid.uuid4(), "xp": 0}
    _run(url, insert, **good)

    for bad in (
        good,  # the same (user, endpoint, key)
        {**good, "k": "short"},
        {**good, "k": "k" * 129},
        {**good, "k": "key-00000002", "fp": "c" * 63},
        {**good, "k": "key-00000003", "xp": -1},
    ):
        with pytest.raises(IntegrityError):
            _run(url, insert, **bad)
    with pytest.raises(IntegrityError):
        _run(url, "UPDATE quiz_attempt SET quiz_version = 'short' WHERE id = :a", a=ATTEMPT)
