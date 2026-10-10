"""The Part III commands against the suite's committed test database — ADR 0012 (A4, A5).

Dry runs write nothing (their transaction is read-only), a load is idempotent,
``--expect-no-changes`` holds after a load, and an empty ledger applies
nothing. The URL is the suite's ``TEST_DATABASE_URL``, passed explicitly:
never the application's ``DATABASE_URL``. Every Part III row is removed
before and after each test.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

import scripts.apply_part_iii_reviews as apply_cli
import scripts.load_part_iii as load_cli
import scripts.validate_part_iii as validate_cli
from app.db.models.content import Article, ContentReview, ContentSource
from scripts.part_iii.db import session_scope
from scripts.part_iii.source import SOURCE_ROW


async def _count(url: str) -> tuple[int, int, int]:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            sources = await connection.scalar(
                select(func.count())
                .select_from(ContentSource)
                .where(ContentSource.document == SOURCE_ROW["document"])
            )
            articles = await connection.scalar(
                select(func.count()).select_from(Article).where(Article.part == "III")
            )
            reviews = await connection.scalar(select(func.count()).select_from(ContentReview))
            return int(sources or 0), int(articles or 0), int(reviews or 0)
    finally:
        await engine.dispose()


async def _clear(url: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        async with engine.begin() as connection:
            await connection.execute(delete(ContentReview))
            await connection.execute(delete(Article))
            await connection.execute(delete(ContentSource))
    finally:
        await engine.dispose()


@pytest.fixture
def url(migrated_url: SecretStr) -> Iterator[str]:
    raw = migrated_url.get_secret_value()
    asyncio.run(_clear(raw))
    yield raw
    asyncio.run(_clear(raw))


def count(url: str) -> tuple[int, int, int]:
    return asyncio.run(_count(url))


def test_a_dry_run_writes_nothing(url: str) -> None:
    assert load_cli.main(["--dry-run"], url=url) == 0
    assert load_cli.main(["--expect-no-changes"], url=url) == 1  # everything is still to load


def test_the_counts_after_a_dry_run_are_unchanged(url: str) -> None:
    before = count(url)
    assert load_cli.main(["--dry-run"], url=url) == 0
    assert count(url) == before == (0, 0, 0)


async def test_a_read_only_session_refuses_writes(url: str) -> None:
    with pytest.raises(DBAPIError, match="read-only"):
        async with session_scope(url, read_only=True) as session:
            await session.execute(text("CREATE TEMPORARY TABLE fixture_probe (x int)"))


def test_load_is_idempotent_and_validates(url: str) -> None:
    assert load_cli.main([], url=url) == 0
    assert count(url) == (1, 30, 0)
    assert load_cli.main([], url=url) == 0
    assert load_cli.main(["--expect-no-changes"], url=url) == 0
    assert count(url) == (1, 30, 0)
    assert validate_cli.main([], url=url) == 0


def test_validation_fails_before_any_load(url: str) -> None:
    assert validate_cli.main([], url=url) == 1


def test_an_empty_ledger_applies_nothing(url: str, tmp_path: Path) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    assert load_cli.main([], url=url) == 0

    assert apply_cli.main(["--check", "--ledger", str(empty)]) == 0
    assert apply_cli.main(["--dry-run", "--ledger", str(empty)], url=url) == 0
    assert apply_cli.main(["--ledger", str(empty)], url=url) == 0
    assert count(url) == (1, 30, 0)  # no review row, nothing verified
