"""Learn module data access — ADR 0013 ("API contract", A7; addendum R4, R5),
REQ-CNT-003, REQ-PERF-004.

Database access only: no HTTP errors, no envelopes and no writes. Every query here sees
only **served** rows, so a draft module, or an Article that is not served, can never
leave this module:

- a module is served when it is ``verified``: ``learning_module`` has no supersession
  columns, and ``superseded`` is a status of its own (ADR 0013);
- an Article is served when it is ``verified`` and not superseded (REQ-CNT-003), the
  rule of ``articles_repo``;
- a module's Articles are those reached by a ``(learning_module, explains, article)``
  relation from it (A7). No other relation type, endpoint type or direction counts.

A page costs two statements whatever its size: a count, and the page with each module's
``article_count`` as a correlated subquery (REQ-PERF-004: no N+1). A detail costs two
whatever its Article count: the module joined to its ``content_source``, then its
linked, served Articles.

Order: modules by ``order_index``, then ``id``. A module's Articles in the Articles list
order (ADR 0013, P2; R5): the number's numeric prefix, then the number, so
21 < 21A < 22, then ``id``.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, Integer, Row, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.db.models.content import Article, ContentRelation, ContentSource, LearningModule
from app.db.models.enums import ContentType, RelationType, VerificationStatus

#: Leading digits of an Article number: "21A" → "21" (PostgreSQL POSIX regex).
_NUMERIC_PREFIX = "^[0-9]+"

#: One list row, in ``LearnModuleListItem`` order.
ListRow = Row[
    tuple[
        uuid.UUID,
        str | None,
        str | None,
        int | None,
        int,
        VerificationStatus,
        datetime | None,
        uuid.UUID,
    ]
]

#: One linked Article, in ``LearnModuleArticle`` order.
ArticleRow = Row[tuple[uuid.UUID, str, str | None, str | None, str | None]]


def _served_module() -> ColumnElement[bool]:
    """A module is served when it is verified (it has no supersession columns)."""
    return LearningModule.verification_status == VerificationStatus.VERIFIED


def _served_article() -> ColumnElement[bool]:
    """REQ-CNT-003: only verified Articles that nothing has superseded."""
    return (Article.verification_status == VerificationStatus.VERIFIED) & (
        Article.superseded_by_id.is_(None)
    )


def _explains(module_id: InstrumentedAttribute[uuid.UUID] | uuid.UUID) -> ColumnElement[bool]:
    """A ``(learning_module, explains, article)`` relation from ``module_id`` to a served
    Article (A7): the only edge that links a module to an Article."""
    return (
        (ContentRelation.from_type == ContentType.LEARNING_MODULE)
        & (ContentRelation.from_id == module_id)
        & (ContentRelation.relation_type == RelationType.EXPLAINS)
        & (ContentRelation.to_type == ContentType.ARTICLE)
        & (ContentRelation.to_id == Article.id)
        & _served_article()
    )


def _article_count() -> ColumnElement[int]:
    """The module's linked, served Articles, correlated to the outer module row.

    ``uq_content_relation_edge`` allows one row per edge, so no Article counts twice.
    """
    return (
        select(func.count())
        .select_from(ContentRelation)
        .join(Article, ContentRelation.to_id == Article.id)
        .where(_explains(LearningModule.id))
        .correlate(LearningModule)
        .scalar_subquery()
    )


class LearnRepository:
    """Served-module queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self) -> int:
        statement = select(func.count()).select_from(LearningModule).where(_served_module())
        return int(await self._session.scalar(statement) or 0)

    async def page(self, *, offset: int, limit: int) -> Sequence[ListRow]:
        """One page of list columns, by ``order_index`` then ``id`` — one statement."""
        statement = (
            select(
                LearningModule.id,
                LearningModule.title,
                LearningModule.topic,
                LearningModule.order_index,
                _article_count().label("article_count"),
                LearningModule.verification_status,
                LearningModule.reviewed_at,
                LearningModule.source_id,
            )
            .where(_served_module())
            .order_by(LearningModule.order_index, LearningModule.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()

    async def find(self, module_id: uuid.UUID) -> tuple[LearningModule, ContentSource] | None:
        """A served module with its source, or None — one statement."""
        statement = (
            select(LearningModule, ContentSource)
            .join(ContentSource, LearningModule.source_id == ContentSource.id)
            .where(LearningModule.id == module_id, _served_module())
        )
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])

    async def articles(self, module_id: uuid.UUID) -> Sequence[ArticleRow]:
        """The module's linked, served Articles in the Articles list order — one statement."""
        prefix = cast(func.substring(Article.number, _NUMERIC_PREFIX), Integer)
        statement = (
            select(Article.id, Article.number, Article.part, Article.chapter, Article.title)
            .join(ContentRelation, ContentRelation.to_id == Article.id)
            .where(_explains(module_id))
            .order_by(prefix, Article.number, Article.id)
        )
        return (await self._session.execute(statement)).all()
