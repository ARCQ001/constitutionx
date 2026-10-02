"""``ArticlesService`` over a stub repository — §9.8 (REQ-API-013); ADR 0012.

The service passes the request through to the repository unchanged, maps rows
onto the response models, and turns "not served" into ``ARTICLE_NOT_FOUND``.
Every value is synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any, cast

import pytest

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.db.models.content import Article, ContentSource
from app.db.models.enums import SourceType, VerificationStatus
from app.repositories.articles_repo import ArticleFilters, ArticlesRepository, ListRow
from app.services.articles_service import ArticleListQuery, ArticlesService

NOW = datetime(2026, 10, 2, 9, 0, 0, tzinfo=UTC)


class _StubRepository:
    def __init__(self, rows: Sequence[Any] = (), found: Any = None, total: int = 0) -> None:
        self.rows, self.found, self.total = rows, found, total
        self.calls: list[tuple[Any, ...]] = []

    async def count(self, filters: ArticleFilters) -> int:
        self.calls.append(("count", filters))
        return self.total

    async def page(
        self, filters: ArticleFilters, *, descending: bool, offset: int, limit: int
    ) -> Sequence[ListRow]:
        self.calls.append(("page", filters, descending, offset, limit))
        return cast(Sequence[ListRow], self.rows)

    async def find(self, article_id: uuid.UUID) -> Any:
        self.calls.append(("find", article_id))
        return self.found


def _service(repo: _StubRepository) -> ArticlesService:
    return ArticlesService(cast(ArticlesRepository, repo))


def _list_row(number: str) -> tuple[Any, ...]:
    return (
        uuid.uuid4(),
        number,
        "III",
        None,
        f"Fixture {number}",
        VerificationStatus.VERIFIED,
        NOW,
        uuid.uuid4(),
    )


async def test_a_list_passes_filters_order_and_bounds_through() -> None:
    repo = _StubRepository(rows=[_list_row("14"), _list_row("21A")], total=42)
    query = ArticleListQuery(
        page=PageParams(page=3, page_size=2), part="III", number=None, descending=True
    )

    page = await _service(repo).list_articles(query)

    filters = ArticleFilters(part="III", number=None)
    assert repo.calls == [("count", filters), ("page", filters, True, 4, 2)]
    assert [item.number for item in page.data] == ["14", "21A"]
    assert page.meta.model_dump() == {"page": 3, "page_size": 2, "total": 42, "has_next": True}


async def test_an_unserved_article_is_article_not_found() -> None:
    article_id = uuid.uuid4()
    repo = _StubRepository(found=None)

    with pytest.raises(AppError) as caught:
        await _service(repo).get_article(article_id)

    assert caught.value.code is ErrorCode.ARTICLE_NOT_FOUND
    assert repo.calls == [("find", article_id)]


async def test_a_detail_carries_its_source_and_never_the_reviewer() -> None:
    source = ContentSource(
        id=uuid.uuid4(),
        authority="Fixture authority",
        document="fixture-document",
        source_type=SourceType.CONSTITUTION,
        version="fixture-1",
        effective_date=date(2026, 5, 1),
        licence_note="Synthetic",
    )
    article = Article(
        id=uuid.uuid4(),
        number="14",
        part="III",
        title="Fixture 14",
        official_text="Fixture text.",
        source_id=source.id,
        verification_status=VerificationStatus.VERIFIED,
        reviewer_id=uuid.uuid4(),
        reviewed_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )

    detail = await _service(_StubRepository(found=(article, source))).get_article(article.id)

    dumped = detail.model_dump(mode="json")
    assert "reviewer_id" not in dumped
    assert str(article.reviewer_id) not in repr(dumped)
    assert dumped["source"] == {
        "id": str(source.id),
        "authority": "Fixture authority",
        "document": "fixture-document",
        "source_type": "constitution",
        "version": "fixture-1",
        "effective_date": "2026-05-01",
    }
    assert dumped["reviewed_at"] == dumped["created_at"] == "2026-10-02T09:00:00Z"
