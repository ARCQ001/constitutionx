"""ORM metadata against the §10 transcription — REQ-DB-001, REQ-DB-002, REQ-DB-003,
REQ-DB-005, REQ-JSN-001, REQ-VID-002, REQ-MOD-003, REQ-DOC-007; ADR 0010.

No database is needed: this checks the declared models. The same transcription
is checked against the migrated database in ``tests/database/``.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import CheckConstraint, Column, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import UnaryExpression

from app.db.models import Base  # importing the package registers every table
from app.db.types import UnspecifiedJSONB, ValidatedJSONB
from tests.schema_spec import TABLES, UNSPECIFIED

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]
RECORD_COLUMNS = {"id", "created_at", "updated_at"}
_TYPE_NAMES = {
    "TEXT": "text",
    "UUID": "uuid",
    "TIMESTAMP WITH TIME ZONE": "timestamptz",
    "DATE": "date",
    "INTEGER": "int4",
    "BIGINT": "int8",
    "BOOLEAN": "bool",
    "JSONB": "jsonb",
    "CITEXT": "citext",
    "NUMERIC(5, 2)": "numeric(5,2)",
}


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def _udt(column: Column[object]) -> str:
    compiled = column.type.compile(dialect=DIALECT)
    return _TYPE_NAMES.get(compiled, compiled)  # an enum compiles to its type name


def _index_expressions(table: Table) -> dict[str, tuple[str, ...]]:
    found: dict[str, tuple[str, ...]] = {}
    for index in table.indexes:
        parts = []
        for expression in index.expressions:
            if isinstance(expression, UnaryExpression) and expression.modifier is operators.desc_op:
                parts.append(f"{expression.element.name} DESC")
            else:
                parts.append(expression.name)  # type: ignore[union-attr]
        found[str(index.name)] = tuple(parts)
    return found


def test_the_tables_are_exactly_the_transcribed_section_10_tables() -> None:
    assert set(Base.metadata.tables) == set(TABLES)


@pytest.mark.parametrize("name", sorted(TABLES))
def test_every_table_has_the_required_record_columns(name: str) -> None:
    """REQ-DB-001 and ADR 0010 A5(i)."""
    table = _table(name)
    id_column, created, updated = table.c.id, table.c.created_at, table.c.updated_at

    assert [column.name for column in table.primary_key.columns] == ["id"]
    assert _udt(id_column) == "uuid"
    assert "gen_random_uuid()" in str(id_column.server_default.arg)  # type: ignore[union-attr]
    for column in (created, updated):
        assert _udt(column) == "timestamptz"
        assert column.nullable is False
        assert "now()" in str(column.server_default.arg)  # type: ignore[union-attr]
    assert updated.onupdate is not None


@pytest.mark.parametrize("name", sorted(TABLES))
def test_columns_types_and_nullability_match_section_10(name: str) -> None:
    table, spec = _table(name), TABLES[name]

    assert {c.name for c in table.columns} == RECORD_COLUMNS | set(spec.columns)
    for column_name, expected in spec.columns.items():
        column = table.c[column_name]
        assert (_udt(column), column.nullable) == (expected.udt, expected.nullable), column_name


@pytest.mark.parametrize("name", sorted(TABLES))
def test_every_foreign_key_declares_its_approved_on_delete(name: str) -> None:
    """REQ-DB-002 (explicit ON DELETE) with the ADR 0010 P3-D9 policy."""
    table, spec = _table(name), TABLES[name]
    declared = {
        fk.parent.name: (fk.column.table.name, str(fk.ondelete)) for fk in table.foreign_keys
    }
    expected = {column: col.references for column, col in spec.columns.items() if col.references}

    assert all(fk.ondelete for fk in table.foreign_keys)
    assert declared == expected


@pytest.mark.parametrize("name", sorted(TABLES))
def test_unique_and_check_constraints_match_section_10(name: str) -> None:
    table, spec = _table(name), TABLES[name]
    unique = {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    checks = {
        str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert unique == set(spec.unique)
    assert checks == set(spec.checks)


@pytest.mark.parametrize("name", sorted(TABLES))
def test_indexes_are_exactly_the_section_10_indexes(name: str) -> None:
    """P3-D16: §10's indexes and no others (PK/UNIQUE indexes are implicit)."""
    assert _index_expressions(_table(name)) == TABLES[name].indexes


@pytest.mark.parametrize("name", sorted(TABLES))
def test_jsonb_columns_are_bound_to_their_section_11_model(name: str) -> None:
    """REQ-JSN-001: every JSONB column validated — or fail-closed where §11 has no model."""
    table, spec = _table(name), TABLES[name]
    for column_name, col in spec.columns.items():
        column_type = table.c[column_name].type
        if col.jsonb_model == UNSPECIFIED:
            assert isinstance(column_type, UnspecifiedJSONB), column_name
        elif col.jsonb_model:
            assert isinstance(column_type, ValidatedJSONB), column_name
            assert column_type.model.__name__ == col.jsonb_model, column_name
        else:
            assert not isinstance(column_type, ValidatedJSONB | UnspecifiedJSONB), column_name


def test_no_column_can_hold_binary_data() -> None:
    """REQ-VID-002: no BYTEA, no blob — the database stores metadata and keys only."""
    for table in Base.metadata.tables.values():
        for column in table.columns:
            assert column.type.compile(dialect=DIALECT) != "BYTEA", (table.name, column.name)


def test_constraint_and_index_names_are_valid_and_unique() -> None:
    """Deterministic names (P3-D3), within PostgreSQL's 63-character limit."""
    names: list[str] = []
    for table in Base.metadata.tables.values():
        ddl = str(CreateTable(table).compile(dialect=DIALECT))
        names += re.findall(r"CONSTRAINT (\w+)", ddl)
        # the name the DDL uses ("CREATE [UNIQUE] INDEX <name> ...", so not a fixed word index)
        names += [
            re.search(r"INDEX (\w+)", str(CreateIndex(index).compile(dialect=DIALECT))).group(1)  # type: ignore[union-attr]
            for index in table.indexes
        ]

    assert names
    assert all(len(name) <= 63 for name in names)
    assert len(names) == len(set(names))
