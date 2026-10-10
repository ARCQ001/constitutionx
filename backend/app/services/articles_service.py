"""Articles Explorer reads — §9.8 (REQ-API-013), REQ-CNT-003; ADR 0012.

Read-only and deterministic: the service turns repository rows into the §9.8
response models and decides "not found". An Article that exists but is not
served — not ``verified``, or superseded — is not found, exactly like one that
does not exist (§9.8), so a draft's existence is never disclosed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.repositories.articles_repo import LIST_COLUMNS, ArticleFilters, ArticlesRepository
from app.schemas.articles import ArticleDetail, ArticleListItem
from app.schemas.envelope import PageEnvelope
from app.schemas.provenance import SourceProvenance

_LIST_FIELDS = tuple(column.key for column in LIST_COLUMNS)


@dataclass(frozen=True, slots=True)
class ArticleListQuery:
    """A validated ``GET /articles`` request (§9.4, §9.8); ``None`` means not filtered."""

    page: PageParams
    part: str | None = None
    number: str | None = None
    descending: bool = False


class ArticlesService:
    """The Articles Explorer's read use cases, over one request's repository."""

    def __init__(self, repo: ArticlesRepository) -> None:
        self._repo = repo

    async def list_articles(self, query: ArticleListQuery) -> PageEnvelope[ArticleListItem]:
        """One bounded page of served Articles and its §9.4 ``meta``."""
        filters = ArticleFilters(part=query.part, number=query.number)
        total = await self._repo.count(filters)
        rows = await self._repo.page(
            filters,
            descending=query.descending,
            offset=query.page.offset,
            limit=query.page.limit,
        )
        items = [ArticleListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_article(self, article_id: uuid.UUID) -> ArticleDetail:
        """A served Article with its provenance; ``ARTICLE_NOT_FOUND`` otherwise."""
        found = await self._repo.find(article_id)
        if found is None:
            raise AppError(ErrorCode.ARTICLE_NOT_FOUND)
        article, source = found
        return ArticleDetail(
            id=article.id,
            number=article.number,
            part=article.part,
            chapter=article.chapter,
            title=article.title,
            verification_status=article.verification_status,
            reviewed_at=article.reviewed_at,
            source_id=article.source_id,
            official_text=article.official_text,
            simplified_explanation=article.simplified_explanation,
            key_points=article.key_points,
            supersedes_id=article.supersedes_id,
            superseded_by_id=article.superseded_by_id,
            created_at=article.created_at,
            updated_at=article.updated_at,
            source=SourceProvenance(
                id=source.id,
                authority=source.authority,
                document=source.document,
                source_type=source.source_type,
                version=source.version,
                effective_date=source.effective_date,
            ),
        )
