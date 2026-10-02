"""``ArticlesRepository`` on a migrated database — §9.8 (REQ-API-013), REQ-CNT-003,
REQ-API-008; ADR 0012.

Each test runs in a transaction that is rolled back, and scopes its rows by a
part label of its own, so nothing else in the database can change the answer.
Every value is synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import VerificationStatus
from app.repositories.articles_repo import LIST_COLUMNS, ArticleFilters, ArticlesRepository
from tests.database import factories

VERIFIED = VerificationStatus.VERIFIED


def _part() -> str:
    return f"fixture-part-{uuid.uuid4().hex[:12]}"


async def _served(session: AsyncSession, part: str, number: str, **overrides: object) -> uuid.UUID:
    reviewer = await factories.user(session)
    row = await factories.article(
        session,
        number=number,
        part=part,
        verification_status=VERIFIED,
        reviewer_id=reviewer.id,
        **overrides,
    )
    return row.id


async def test_count_and_page_see_only_served_rows(session: AsyncSession) -> None:
    part = _part()
    served = await _served(session, part, "14")
    await factories.article(session, number="15", part=part)  # draft
    await _served(session, part, "16", superseded_by_id=uuid.uuid4())
    for status in (VerificationStatus.SUPERSEDED, VerificationStatus.RETIRED):
        await factories.article(session, number="17", part=part, verification_status=status)
    repo = ArticlesRepository(session)
    filters = ArticleFilters(part=part)

    rows = await repo.page(filters, descending=False, offset=0, limit=100)

    assert await repo.count(filters) == 1
    assert [row.id for row in rows] == [served]


async def test_a_page_row_is_exactly_the_list_columns(session: AsyncSession) -> None:
    part = _part()
    article_id = await _served(session, part, "21A", title="Fixture title")

    (row,) = await ArticlesRepository(session).page(
        ArticleFilters(part=part), descending=False, offset=0, limit=1
    )

    assert tuple(row._fields) == tuple(column.key for column in LIST_COLUMNS)
    assert (row.id, row.number, row.title, row.verification_status) == (
        article_id,
        "21A",
        "Fixture title",
        VERIFIED,
    )


async def test_order_offset_and_limit(session: AsyncSession) -> None:
    part = _part()
    for number in ("100", "21A", "9", "21", "22"):
        await _served(session, part, number)
    repo = ArticlesRepository(session)
    filters = ArticleFilters(part=part)

    ascending = await repo.page(filters, descending=False, offset=0, limit=10)
    descending = await repo.page(filters, descending=True, offset=0, limit=10)
    middle = await repo.page(filters, descending=False, offset=1, limit=2)

    assert [row.number for row in ascending] == ["9", "21", "21A", "22", "100"]
    assert [row.number for row in descending] == ["100", "22", "21A", "21", "9"]
    assert [row.number for row in middle] == ["21", "21A"]


async def test_the_number_filter_is_exact(session: AsyncSession) -> None:
    part = _part()
    for number in ("21", "21A", "121"):
        await _served(session, part, number)
    repo = ArticlesRepository(session)

    rows = await repo.page(
        ArticleFilters(part=part, number="21"), descending=False, offset=0, limit=10
    )

    assert [row.number for row in rows] == ["21"]
    assert await repo.count(ArticleFilters(part=part, number="2")) == 0


async def test_find_returns_a_served_article_with_its_source(session: AsyncSession) -> None:
    article_id = await _served(session, _part(), "14")
    draft = await factories.article(session, number="15", part=_part())
    repo = ArticlesRepository(session)

    found = await repo.find(article_id)

    assert found is not None
    article, source = found
    assert article.id == article_id
    assert source.id == article.source_id
    assert await repo.find(draft.id) is None
    assert await repo.find(uuid.uuid4()) is None
