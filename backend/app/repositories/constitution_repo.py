"""Whole-Constitution reads — migration 0013, ADR 0019; REQ-CNT-003.

Database access only, and only **served** rows: ``verified`` and not superseded, for Articles,
structural units and explanations alike, so a draft can never leave this module. Reads are
bounded: the outline is two statements (units, then Articles with their source details); a
reader view is a handful of single-row statements; search runs at most three bounded queries.
No AI call is made anywhere here.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Integer, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import (
    ArticleExplanation,
    ArticleSourceDetail,
    ConstitutionNode,
    ConstitutionNodeExplanation,
)
from app.db.models.content import Article, ContentReview, ContentSource
from app.db.models.enums import ContentType, ReviewAction, VerificationStatus
from app.db.models.identity import Bookmark
from app.schemas.jsonb.constitution import LAYOUT_APPROVAL_MARK

_NUMERIC_PREFIX = "^[0-9]+"


def _served_article() -> ColumnElement[bool]:
    return (Article.verification_status == VerificationStatus.VERIFIED) & (
        Article.superseded_by_id.is_(None)
    )


def _served_node() -> ColumnElement[bool]:
    return (ConstitutionNode.verification_status == VerificationStatus.VERIFIED) & (
        ConstitutionNode.superseded_by_id.is_(None)
    )


def _served_explanation() -> ColumnElement[bool]:
    return (ArticleExplanation.verification_status == VerificationStatus.VERIFIED) & (
        ArticleExplanation.superseded_by_id.is_(None)
    )


def _served_unit_explanation() -> ColumnElement[bool]:
    return (ConstitutionNodeExplanation.verification_status == VerificationStatus.VERIFIED) & (
        ConstitutionNodeExplanation.superseded_by_id.is_(None)
    )


def like_pattern(query: str) -> str:
    """``%query%`` with the LIKE metacharacters escaped (the query is data, never syntax)."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@dataclass(frozen=True, slots=True)
class IndexRow:
    """One served Article in the outline and navigation index: no text."""

    id: uuid.UUID
    number: str
    title: str | None
    part: str | None
    source_id: uuid.UUID
    has_text: bool
    order_index: int | None
    node_id: uuid.UUID | None
    legal_status: str | None


@dataclass(frozen=True, slots=True)
class ArticleRow:
    article: Article
    detail: ArticleSourceDetail | None


class ConstitutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def source(self, source_id: uuid.UUID) -> ContentSource | None:
        return await self._session.get(ContentSource, source_id)

    async def served_nodes(self) -> Sequence[ConstitutionNode]:
        statement = (
            select(ConstitutionNode).where(_served_node()).order_by(ConstitutionNode.order_index)
        )
        return (await self._session.execute(statement)).scalars().all()

    async def article_index(self) -> list[IndexRow]:
        """Every served Article, light columns only (never its text), in printed order."""
        prefix = cast(func.substring(Article.number, _NUMERIC_PREFIX), Integer)
        statement = (
            select(
                Article.id,
                Article.number,
                Article.title,
                Article.part,
                Article.source_id,
                Article.official_text.is_not(None),
                ArticleSourceDetail.order_index,
                ArticleSourceDetail.node_id,
                ArticleSourceDetail.legal_status,
            )
            .outerjoin(ArticleSourceDetail, ArticleSourceDetail.article_id == Article.id)
            .where(_served_article())
            .order_by(ArticleSourceDetail.order_index.nulls_last(), prefix, Article.number)
        )
        return [IndexRow(*row) for row in (await self._session.execute(statement)).all()]

    async def served_article_rows(self) -> list[ArticleRow]:
        """Every served Article in full, with its source detail: the offline pack only."""
        statement = (
            select(Article, ArticleSourceDetail)
            .outerjoin(ArticleSourceDetail, ArticleSourceDetail.article_id == Article.id)
            .where(_served_article())
        )
        return [ArticleRow(a, d) for a, d in (await self._session.execute(statement)).all()]

    async def served_explanations(self, language: str) -> Sequence[ArticleExplanation]:
        """The newest served explanation of each Article in ``language``."""
        statement = (
            select(ArticleExplanation)
            .where(ArticleExplanation.language == language, _served_explanation())
            .order_by(ArticleExplanation.article_id, ArticleExplanation.version.desc())
            .distinct(ArticleExplanation.article_id)
        )
        return (await self._session.execute(statement)).scalars().all()

    async def node(self, node_id: uuid.UUID) -> ConstitutionNode | None:
        statement = select(ConstitutionNode).where(ConstitutionNode.id == node_id, _served_node())
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def article(self, article_id: uuid.UUID) -> ArticleRow | None:
        statement = (
            select(Article, ArticleSourceDetail)
            .outerjoin(ArticleSourceDetail, ArticleSourceDetail.article_id == Article.id)
            .where(Article.id == article_id, _served_article())
        )
        row = (await self._session.execute(statement)).first()
        return None if row is None else ArticleRow(row[0], row[1])

    async def explanation(self, article_id: uuid.UUID, language: str) -> ArticleExplanation | None:
        statement = (
            select(ArticleExplanation)
            .where(
                ArticleExplanation.article_id == article_id,
                ArticleExplanation.language == language,
                _served_explanation(),
            )
            .order_by(ArticleExplanation.version.desc())
            .limit(1)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def unit_explanation(
        self, node_id: uuid.UUID, language: str
    ) -> ConstitutionNodeExplanation | None:
        statement = (
            select(ConstitutionNodeExplanation)
            .where(
                ConstitutionNodeExplanation.node_id == node_id,
                ConstitutionNodeExplanation.language == language,
                _served_unit_explanation(),
            )
            .order_by(ConstitutionNodeExplanation.version.desc())
            .limit(1)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def approved_layouts(self) -> frozenset[tuple[uuid.UUID, str]]:
        """(Article or unit id, structure fingerprint) for every approved reading layout."""
        statement = select(ContentReview.content_id, ContentReview.notes).where(
            ContentReview.content_type.in_([ContentType.ARTICLE, ContentType.CONSTITUTION_NODE]),
            ContentReview.action == ReviewAction.APPROVED,
            ContentReview.notes.contains(LAYOUT_APPROVAL_MARK, autoescape=True),
        )
        found: set[tuple[uuid.UUID, str]] = set()
        for content_id, notes in (await self._session.execute(statement)).all():
            for part in (notes or "").split(LAYOUT_APPROVAL_MARK)[1:]:
                found.add((content_id, part[:64]))
        return frozenset(found)

    async def explained_unit_ids(self, language: str) -> set[uuid.UUID]:
        statement = select(ConstitutionNodeExplanation.node_id).where(
            ConstitutionNodeExplanation.language == language, _served_unit_explanation()
        )
        return set((await self._session.execute(statement)).scalars().all())

    async def served_unit_explanations(
        self, language: str
    ) -> Sequence[ConstitutionNodeExplanation]:
        """The newest served explanation of each unit in ``language``."""
        statement = (
            select(ConstitutionNodeExplanation)
            .where(ConstitutionNodeExplanation.language == language, _served_unit_explanation())
            .order_by(
                ConstitutionNodeExplanation.node_id, ConstitutionNodeExplanation.version.desc()
            )
            .distinct(ConstitutionNodeExplanation.node_id)
        )
        return (await self._session.execute(statement)).scalars().all()

    async def explained_article_ids(self, language: str) -> set[uuid.UUID]:
        statement = select(ArticleExplanation.article_id).where(
            ArticleExplanation.language == language, _served_explanation()
        )
        return set((await self._session.execute(statement)).scalars().all())

    async def search_articles(
        self, pattern: str, limit: int, titles_only: bool = False
    ) -> Sequence[ArticleRow]:
        """Served Articles whose title (or, unless ``titles_only``, text) contains the pattern
        (case-insensitive), in printed order."""
        found: ColumnElement[bool] = Article.title.ilike(pattern, escape="\\")
        if not titles_only:
            found = or_(found, Article.official_text.ilike(pattern, escape="\\"))
        statement = (
            select(Article, ArticleSourceDetail)
            .outerjoin(ArticleSourceDetail, ArticleSourceDetail.article_id == Article.id)
            .where(_served_article(), found)
            .order_by(ArticleSourceDetail.order_index.nulls_last(), Article.number)
            .limit(limit)
        )
        return [ArticleRow(a, d) for a, d in (await self._session.execute(statement)).all()]

    async def search_nodes(
        self, pattern: str, limit: int, titles_only: bool = False
    ) -> Sequence[ConstitutionNode]:
        found: ColumnElement[bool] = ConstitutionNode.title.ilike(pattern, escape="\\")
        if not titles_only:
            found = or_(found, ConstitutionNode.official_text.ilike(pattern, escape="\\"))
        statement = (
            select(ConstitutionNode)
            .where(_served_node(), found)
            .order_by(ConstitutionNode.order_index)
            .limit(limit)
        )
        return (await self._session.execute(statement)).scalars().all()

    # --- bookmarks (the existing ``bookmark`` table) ---------------------------------------

    async def bookmarks(self, user_id: uuid.UUID) -> Sequence[Bookmark]:
        statement = (
            select(Bookmark)
            .where(
                Bookmark.user_id == user_id,
                Bookmark.content_type.in_([ContentType.ARTICLE, ContentType.CONSTITUTION_NODE]),
            )
            .order_by(Bookmark.created_at.desc(), Bookmark.id)
        )
        return (await self._session.execute(statement)).scalars().all()

    async def bookmark(
        self, user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> Bookmark | None:
        statement = select(Bookmark).where(
            Bookmark.user_id == user_id,
            Bookmark.content_type == content_type,
            Bookmark.content_id == content_id,
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def add_bookmark(
        self, user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> Bookmark:
        """Inside a savepoint, so a concurrent duplicate fails alone and the caller can re-read."""
        row = Bookmark(user_id=user_id, content_type=content_type, content_id=content_id)
        async with self._session.begin_nested():
            self._session.add(row)
        await self._session.refresh(row)  # created_at is the database's own time
        return row

    async def delete_bookmark(self, row: Bookmark) -> None:
        await self._session.delete(row)
        await self._session.flush()

    async def commit(self) -> None:
        await self._session.commit()
