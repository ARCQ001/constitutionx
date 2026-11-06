"""The migration chain — §42 Phase 3 gate ("upgrade and downgrade clean on a fresh
DB"), REQ-DB-004, REQ-GRN-004, REQ-CI-001 stage 11; ADR 0010, P3-D3.

These run synchronously: Alembic drives its own event loop in ``env.py``. Each
test leaves the test database at ``head`` for the tests that follow.
"""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from pydantic import SecretStr
from sqlalchemy import column, inspect, select, table
from sqlalchemy.dialects.postgresql.base import PGInspector
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from tests.database.conftest import alembic_config
from tests.schema_spec import TABLES

REVISIONS = [
    "0001",
    "0002",
    "0003",
    "0004",
    "0005",
    "0006",
    "0007",
    "0008",
    "0009",
    "0010",
    "0011",
    "0012",
    "0013",
    "0014",
]
# Tables and enum types that exist once each revision is applied.
TABLES_AFTER = [9, 17, 20, 24, 28, 35, 39, 40, 40, 46, 46, 46, 50, 53]
ENUMS_AFTER = [4, 8, 9, 11, 13, 15, 18, 19, 19, 23, 23, 23, 23, 23]
BOOKKEEPING = {"alembic_version"}


@dataclass(frozen=True)
class SchemaState:
    tables: set[str]
    enums: set[str]
    citext: bool


def _read_state(connection: Connection) -> SchemaState:
    inspector = inspect(connection)
    assert isinstance(inspector, PGInspector)
    enums = {enum["name"] for enum in inspector.get_enums()}
    extensions = table("pg_extension", column("extname"))
    citext = connection.execute(
        select(extensions.c.extname).where(extensions.c.extname == "citext")
    ).first()
    return SchemaState(set(inspector.get_table_names()) - BOOKKEEPING, enums, citext is not None)


def state(url: SecretStr) -> SchemaState:
    async def read() -> SchemaState:
        engine = create_async_engine(url.get_secret_value(), poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(_read_state)
        finally:
            await engine.dispose()

    return asyncio.run(read())


CLEAN = SchemaState(tables=set(), enums=set(), citext=False)


def test_the_chain_is_linear_and_starts_at_revision_1(migrated_url: SecretStr) -> None:
    """REQ-GRN-004: the schema history starts at revision 1; P3-D3's seven, then 0008
    (spec v3.4, ADR 0014)."""
    scripts = ScriptDirectory.from_config(alembic_config(migrated_url))

    assert scripts.get_heads() == ["0014"]
    first = scripts.get_revision("0001")
    assert first is not None
    assert first.down_revision is None
    for previous, revision in zip(REVISIONS, REVISIONS[1:], strict=False):
        script = scripts.get_revision(revision)
        assert script is not None
        assert script.down_revision == previous


def test_upgrade_and_downgrade_are_clean_on_a_fresh_database(migrated_url: SecretStr) -> None:
    """The Phase 3 exit gate: head → base leaves nothing behind, and base → head again works."""
    config = alembic_config(migrated_url)

    command.downgrade(config, "base")
    assert state(migrated_url) == CLEAN

    command.upgrade(config, "head")
    upgraded = state(migrated_url)
    assert upgraded.tables == set(TABLES)
    assert len(upgraded.tables) == 53  # 40, §10.8's six (0010, ADR 0016), 0013's four, 0014's three
    assert len(upgraded.enums) == 23
    assert upgraded.citext is True

    command.downgrade(config, "base")
    assert state(migrated_url) == CLEAN
    command.upgrade(config, "head")
    assert state(migrated_url) == upgraded


def test_each_revision_reverses_exactly_what_it_created(migrated_url: SecretStr) -> None:
    """Walk the chain one revision at a time, up and back down (REQ-DB-004)."""
    config = alembic_config(migrated_url)
    command.downgrade(config, "base")

    for tables, enums in zip(TABLES_AFTER, ENUMS_AFTER, strict=True):
        command.upgrade(config, "+1")
        current = state(migrated_url)
        assert (len(current.tables), len(current.enums)) == (tables, enums)

    for tables, enums in zip(TABLES_AFTER[-2::-1], ENUMS_AFTER[-2::-1], strict=True):
        command.downgrade(config, "-1")
        current = state(migrated_url)
        assert (len(current.tables), len(current.enums)) == (tables, enums)

    command.downgrade(config, "base")
    assert state(migrated_url) == CLEAN
    command.upgrade(config, "head")


def test_models_and_migrations_do_not_drift(migrated_url: SecretStr) -> None:
    """``alembic check``: autogenerate finds nothing to change between models and schema."""
    command.check(alembic_config(migrated_url))


def test_the_cli_path_needs_only_database_url(
    migrated_url: SecretStr, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without a URL from the caller, ``env.py`` reads ``DATABASE_URL`` through the
    database-only settings (ADR 0011, D9): no other application variable and no
    ``.env`` is needed. ``alembic current`` only reads the revision."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("DATABASE_URL", migrated_url.get_secret_value())
    monkeypatch.chdir(tmp_path)
    config = alembic_config(migrated_url)
    del config.attributes["database_url"]  # take the path the alembic CLI takes
    output = io.StringIO()
    config.stdout = output

    command.current(config)

    assert REVISIONS[-1] in output.getvalue()
