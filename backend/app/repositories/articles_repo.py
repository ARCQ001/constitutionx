"""Article data access — §7.2, §9.8 (REQ-API-013), REQ-CNT-003, REQ-PERF-004; ADR 0012.

Database access only: no HTTP errors, no envelopes and no writes. Every query
here sees only **served** rows — ``verified`` and not superseded (REQ-CNT-003)
— so a draft, a rejected row or a superseded version can never leave this
module, whatever the caller asks for.

A page costs two statements whatever its size, a count and the page itself,
and the page reads only the list columns, never ``official_text`` (REQ-API-008,
REQ-PERF-004: no N+1). A detail is one statement: the Article joined to its
``content_source``.

Order (§9.8): by the number's numeric prefix, then the number itself, so
21 < 21A < 22, then by ``id``, so every page is stable. ``-number`` reverses
the first two keys; ``id`` always breaks ties ascending.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, Integer, Row, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentSource
from app.db.models.enums import VerificationStatus

#: The columns of a list item, in ``ArticleListItem`` order.
LIST_COLUMNS = (
    Article.id,
    Article.number,
    Article.part,
    Article.chapter,
    Article.title,
    Article.verification_status,
    Article.reviewed_at,
    Article.source_id,
)

#: One list row, typed as ``LIST_COLUMNS`` gives it.
ListRow = Row[
    tuple[
        uuid.UUID,
        str,
        str | None,
        str | None,
        str | None,
        VerificationStatus,
        datetime | None,
        uuid.UUID,
    ]
]

#: Leading digits of an Article number: "21A" → "21" (PostgreSQL POSIX regex).
_NUMERIC_PREFIX = "^[0-9]+"


def _served() -> ColumnElement[bool]:
    """REQ-CNT-003: only verified rows that nothing has superseded."""
    return (Article.verification_status == VerificationStatus.VERIFIED) & (
        Article.superseded_by_id.is_(None)
    )


@dataclass(frozen=True, slots=True)
class ArticleFilters:
    """The §9.8 allow-listed filters; ``None`` means not filtered."""

    part: str | None = None
    number: str | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        conditions = [_served()]
        if self.part is not None:
            conditions.append(Article.part == self.part)
        if self.number is not None:
            conditions.append(Article.number == self.number)
        return conditions


class ArticlesRepository:
    """Served-Article queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self, filters: ArticleFilters) -> int:
        statement = select(func.count()).select_from(Article).where(*filters.conditions())
        return int(await self._session.scalar(statement) or 0)

    async def page(
        self, filters: ArticleFilters, *, descending: bool, offset: int, limit: int
    ) -> Sequence[ListRow]:
        """One page of list columns, in §9.8 order."""
        prefix = cast(func.substring(Article.number, _NUMERIC_PREFIX), Integer)
        keys = (prefix.desc(), Article.number.desc()) if descending else (prefix, Article.number)
        statement = (
            select(*LIST_COLUMNS)
            .where(*filters.conditions())
            .order_by(*keys, Article.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()

    async def find(self, article_id: uuid.UUID) -> tuple[Article, ContentSource] | None:
        """A served Article with its source, or None — one statement."""
        statement = (
            select(Article, ContentSource)
            .join(ContentSource, Article.source_id == ContentSource.id)
            .where(Article.id == article_id, _served())
        )
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])
