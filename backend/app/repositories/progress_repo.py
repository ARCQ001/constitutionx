"""Progress item data access — §10.1 ``progress_item``, REQ-PRG-002, REQ-CACHE-008.

Database access only. One row per ``(user_id, content_type, content_id)``.

**Monotone writes.** ``merge_item`` upserts with SQL that can only move a row forward,
whatever order events arrive in: ``status`` is the greater of the stored and new value
(the ``progress_status`` enum sorts ``not_started < in_progress < completed``),
``score`` the greater (``GREATEST`` ignores NULL), and ``completed_at`` the first one
recorded. A delayed "started" therefore never undoes a completion, and a lower retake
score never replaces a higher one (REQ-CACHE-008). Callers hold the account's totals
lock (``gamification_repo``), so they read the row with ``find_item`` and write it only
when it changes; the SQL rule is the guarantee if they did not.

A page of a user's items costs two statements, a count and the page, whatever its size.
Items sort by ``updated_at`` descending, then ``id``.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Row, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import PROGRESS_STATUS, ContentType, ProgressStatus
from app.db.models.identity import ProgressItem


@dataclass(frozen=True, slots=True)
class ItemState:
    """What a progress row records."""

    status: ProgressStatus
    score: Decimal | None
    completed_at: datetime | None


#: One listed item: content_type, content_id, status, score, completed_at, updated_at.
ItemRow = Row[
    tuple[ContentType, uuid.UUID, ProgressStatus | None, Decimal | None, datetime | None, datetime]
]


def _owned(user_id: uuid.UUID, content_types: Collection[ContentType]) -> ColumnElement[bool]:
    return (ProgressItem.user_id == user_id) & ProgressItem.content_type.in_(list(content_types))


class ProgressRepository:
    """Progress item queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_item(
        self, user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> ItemState | None:
        """The user's row for one content item, locked ``FOR UPDATE``, or None."""
        statement = (
            select(ProgressItem.status, ProgressItem.score, ProgressItem.completed_at)
            .where(
                ProgressItem.user_id == user_id,
                ProgressItem.content_type == content_type,
                ProgressItem.content_id == content_id,
            )
            .with_for_update()
        )
        row = (await self._session.execute(statement)).one_or_none()
        if row is None:
            return None
        status, score, completed_at = row
        return ItemState(status or ProgressStatus.NOT_STARTED, score, completed_at)

    async def merge_item(
        self,
        user_id: uuid.UUID,
        content_type: ContentType,
        content_id: uuid.UUID,
        state: ItemState,
        *,
        at: datetime,
    ) -> ItemState:
        """Insert the row, or move the stored one forward to at least ``state``."""
        new = insert(ProgressItem).values(
            user_id=user_id,
            content_type=content_type,
            content_id=content_id,
            status=state.status,
            score=state.score,
            completed_at=state.completed_at,
            created_at=at,
            updated_at=at,
        )
        statement = new.on_conflict_do_update(
            index_elements=[
                ProgressItem.user_id,
                ProgressItem.content_type,
                ProgressItem.content_id,
            ],
            set_={
                "status": func.greatest(
                    ProgressItem.status, new.excluded.status, type_=PROGRESS_STATUS
                ),
                "score": func.greatest(ProgressItem.score, new.excluded.score),
                "completed_at": func.coalesce(ProgressItem.completed_at, new.excluded.completed_at),
                "updated_at": at,
            },
        ).returning(ProgressItem.status, ProgressItem.score, ProgressItem.completed_at)
        status, score, completed_at = (await self._session.execute(statement)).one()
        return ItemState(status, score, completed_at)

    async def count(self, user_id: uuid.UUID, content_types: Collection[ContentType]) -> int:
        statement = (
            select(func.count()).select_from(ProgressItem).where(_owned(user_id, content_types))
        )
        return int(await self._session.scalar(statement) or 0)

    async def page(
        self,
        user_id: uuid.UUID,
        content_types: Collection[ContentType],
        *,
        offset: int,
        limit: int,
    ) -> Sequence[ItemRow]:
        """One page of the user's items, latest change first — one statement."""
        statement = (
            select(
                ProgressItem.content_type,
                ProgressItem.content_id,
                ProgressItem.status,
                ProgressItem.score,
                ProgressItem.completed_at,
                ProgressItem.updated_at,
            )
            .where(_owned(user_id, content_types))
            .order_by(ProgressItem.updated_at.desc(), ProgressItem.id)
            .offset(offset)
            .limit(limit)
        )
        return (await self._session.execute(statement)).all()
