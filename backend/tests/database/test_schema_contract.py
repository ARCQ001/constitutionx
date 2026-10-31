"""The migrated schema against the §10 transcription — §42 Phase 3 gate ("all §10
tables migrated"), REQ-DB-001/002/003/005, REQ-VID-002, REQ-MOD-003, REQ-CNT-002;
ADR 0010 (P3-D5…D10, P3-D16, A2…A5).

What PostgreSQL actually built — read from its catalog — is compared with
``tests/schema_spec``, which is transcribed from the specification, not from
the models.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import pytest
from pydantic import SecretStr
from sqlalchemy import column, inspect, select, table
from sqlalchemy.dialects.postgresql.base import PGInspector
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.schema_spec import TABLES

RECORD = {"id", "created_at", "updated_at"}
# PostgreSQL stores an explicit ON DELETE NO ACTION exactly like the default,
# so the catalog cannot tell them apart; the explicit declaration itself is
# checked on the metadata (tests/unit/test_db_metadata.py, REQ-DB-002).
DEFAULT_ACTION = "NO ACTION"

_COLUMNS = table(
    "columns",
    column("table_schema"),
    column("table_name"),
    column("column_name"),
    column("udt_name"),
    column("is_nullable"),
    column("column_default"),
    column("numeric_precision"),
    column("numeric_scale"),
    schema="information_schema",
)
_INDEXES = table(
    "pg_indexes", column("schemaname"), column("tablename"), column("indexname"), column("indexdef")
)


@dataclass
class LiveTable:
    columns: dict[str, tuple[str, bool, str | None]] = field(default_factory=dict)
    foreign_keys: dict[str, tuple[str, str]] = field(default_factory=dict)
    unique: set[tuple[str, ...]] = field(default_factory=set)
    checks: list[str] = field(default_factory=list)
    indexes: dict[str, str] = field(default_factory=dict)
    primary_key: list[str] = field(default_factory=list)


@dataclass
class LiveSchema:
    tables: dict[str, LiveTable]
    enums: dict[str, list[str]]


def _read(connection: Connection) -> LiveSchema:
    inspector = inspect(connection)
    assert isinstance(inspector, PGInspector)
    names = set(inspector.get_table_names()) - {"alembic_version"}
    tables = {name: LiveTable() for name in names}
    for row in connection.execute(select(_COLUMNS).where(_COLUMNS.c.table_schema == "public")):
        if row.table_name not in tables:
            continue
        udt = row.udt_name
        if udt == "numeric":
            udt = f"numeric({row.numeric_precision},{row.numeric_scale})"
        tables[row.table_name].columns[row.column_name] = (
            udt,
            row.is_nullable == "YES",
            row.column_default,
        )
    constraint_names: set[str] = set()
    for name, live in tables.items():
        pk = inspector.get_pk_constraint(name)
        live.primary_key = pk["constrained_columns"]
        constraint_names.add(str(pk["name"]))
        for fk in inspector.get_foreign_keys(name):
            action = (fk.get("options") or {}).get("ondelete", DEFAULT_ACTION)
            live.foreign_keys[fk["constrained_columns"][0]] = (fk["referred_table"], action)
        for unique in inspector.get_unique_constraints(name):
            live.unique.add(tuple(unique["column_names"]))
            constraint_names.add(str(unique["name"]))
        live.checks = [str(check["sqltext"]) for check in inspector.get_check_constraints(name)]
    for row in connection.execute(select(_INDEXES).where(_INDEXES.c.schemaname == "public")):
        if row.tablename in tables and row.indexname not in constraint_names:
            tables[row.tablename].indexes[row.indexname] = row.indexdef
    enums = {enum["name"]: list(enum["labels"]) for enum in inspector.get_enums()}
    return LiveSchema(tables, enums)


@pytest.fixture(scope="module")
def live(migrated_url: SecretStr) -> LiveSchema:
    async def read() -> LiveSchema:
        engine = create_async_engine(migrated_url.get_secret_value(), poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(_read)
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_all_49_tables_exist(live: LiveSchema) -> None:
    """§10's 39, ``request_idempotency`` (spec v3.4, 0008), §10.8's six (v3.5, 0010) and the
    three whole-Constitution Learn tables (proposed 0013, ADR 0019) and the three Amendment Act
    tables (proposed 0014)."""
    assert set(live.tables) == set(TABLES)
    assert len(live.tables) == 53


@pytest.mark.parametrize("name", sorted(TABLES))
def test_record_columns(live: LiveSchema, name: str) -> None:
    """REQ-DB-001; ADR 0010 A5(i): timestamps NOT NULL DEFAULT now()."""
    columns = live.tables[name].columns

    assert live.tables[name].primary_key == ["id"]
    assert columns["id"] == ("uuid", False, "gen_random_uuid()")
    assert columns["created_at"] == ("timestamptz", False, "now()")
    assert columns["updated_at"] == ("timestamptz", False, "now()")


@pytest.mark.parametrize("name", sorted(TABLES))
def test_columns_types_nullability_and_defaults(live: LiveSchema, name: str) -> None:
    """Exactly §10's columns; defaults only where §10 gives one (A5(iv): none on status)."""
    spec, columns = TABLES[name], live.tables[name].columns

    assert set(columns) == RECORD | set(spec.columns)
    for column_name, expected in spec.columns.items():
        assert columns[column_name] == (expected.udt, expected.nullable, expected.default), (
            column_name
        )


@pytest.mark.parametrize("name", sorted(TABLES))
def test_foreign_keys_and_on_delete(live: LiveSchema, name: str) -> None:
    """P3-D9 / P3-D4: CASCADE, RESTRICT or NO ACTION exactly as approved."""
    expected = {
        column_name: col.references
        for column_name, col in TABLES[name].columns.items()
        if col.references
    }
    assert live.tables[name].foreign_keys == expected


@pytest.mark.parametrize("name", sorted(TABLES))
def test_unique_and_check_constraints(live: LiveSchema, name: str) -> None:
    spec, found = TABLES[name], live.tables[name]

    assert found.unique == set(spec.unique)
    assert len(found.checks) == len(spec.checks)
    for expression in spec.checks:
        assert any(expression in check for check in found.checks), expression


@pytest.mark.parametrize("name", sorted(TABLES))
def test_indexes_are_exactly_section_10s(live: LiveSchema, name: str) -> None:
    """P3-D16: §10's indexes only — no workload or foreign-key indexes."""
    spec, found = TABLES[name], live.tables[name].indexes

    assert set(found) == set(spec.indexes)
    for index_name, expressions in spec.indexes.items():
        assert f"({', '.join(expressions)})" in found[index_name], index_name


def test_enum_types_and_their_values(live: LiveSchema) -> None:
    """P3-D7 / P3-D8 / A3; REQ-CNT-002; REQ-MOD-003."""
    assert len(live.enums) == 23
    # §10.8 (spec v3.5, migration 0010, ADR 0016)
    assert live.enums["ai_message_role"] == ["user", "assistant"]
    assert live.enums["ai_message_outcome"] == [
        "answered",
        "insufficient_evidence",
        "clarification",
        "failed",
    ]
    assert live.enums["user_document_status"] == ["uploaded", "processing", "ready", "failed"]
    assert live.enums["page_text_status"] == ["text", "scanned", "empty", "ocr"]
    assert live.enums["idempotency_endpoint"] == [  # 0008, then 0009 (ADR 0015)
        "progress.events",
        "quiz.attempts",
        "role_play.decisions",
    ]
    assert live.enums["verification_status"] == [
        "draft",
        "in_review",
        "verified",
        "rejected",
        "superseded",
        "retired",
    ]
    assert live.enums["content_type"] == [
        "article",
        "case",
        "institution",
        "concept",
        "learning_module",
        "visual_module",
        "video",
        "video_caption",
        "video_transcript",
        "question",
        "scenario",
        "quiz",
        "role",  # 0009: ADR 0015 supersedes A3 for Role Play review records
        "role_play_scenario",
        "scenario_rule",  # 0011: proposed D7 (Scenario Engine review records)
        "constitution_node",  # 0013: proposed (ADR 0019)
        "article_explanation",  # 0013: proposed (ADR 0019)
        "node_explanation",  # 0013: proposed (ADR 0019)
        "amendment_act",  # 0014: proposed
        "amendment_act_section",  # 0014: proposed
    ]
    # Scenario Engine and Role Play: the same values, in two distinct types (REQ-MOD-003).
    assert {"scenario_rule_status", "decision_outcome_status"} <= set(live.enums)
    assert live.enums["scenario_rule_status"] == live.enums["decision_outcome_status"]
    assert {"scenario_difficulty", "role_play_session_status"} <= set(live.enums)


def test_no_column_holds_binary_data(live: LiveSchema) -> None:
    """REQ-VID-002: no BYTEA anywhere."""
    for name, found in live.tables.items():
        for column_name, (udt, _, _) in found.columns.items():
            assert udt != "bytea", (name, column_name)


def test_the_36_jsonb_columns_are_exactly_section_10s(live: LiveSchema) -> None:
    """REQ-JSN-001: 22 JSONB columns, every one bound to a §11 model since spec v3.4."""
    found = {
        (name, column_name)
        for name, live_table in live.tables.items()
        for column_name, (udt, _, _) in live_table.columns.items()
        if udt == "jsonb"
    }
    expected = {
        (name, column_name)
        for name, spec in TABLES.items()
        for column_name, col in spec.columns.items()
        if col.udt == "jsonb"
    }
    assert found == expected
    # 22; role_play_step.citations_snapshot (0009, ADR 0015); ai_message.answer and
    # .retrieved_chunk_ids, ai_report.chunk_ids (0010, ADR 0016); ten in the proposed
    # whole-Constitution tables (0013, ADR 0019).
    assert len(found) == 36
