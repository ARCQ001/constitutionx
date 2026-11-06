"""XP ledger and totals data access — §23 (REQ-XP-003 to REQ-XP-005, REQ-XP-008).

Database access only. ``xp_event`` is the ledger and the source of truth;
``user_progress`` holds the materialized total and the streak.

**Locking.** ``lock_totals`` creates the account's ``user_progress`` row if it is
missing (``ON CONFLICT DO NOTHING`` on its unique ``user_id``) and then locks it
``FOR UPDATE`` until the caller commits. Every write that can award XP takes this lock
first, so one account's awards, progress writes and quiz attempts run one at a time,
and the total, the daily repeat cap and the streak are read and written consistently.
Lock order: ``user_progress``, then ``progress_item`` / ``quiz_attempt``, then
``xp_event``. The ledger's own unique key stays the last guarantee: an award inserted
twice is stored once (``ON CONFLICT DO NOTHING``), whatever the lock.

Ledger rows carry the transaction's own clock reading as ``created_at``, so the rows of
one transaction can be found again by that instant, and a local day's repeat awards
are counted on the same clock that wrote them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.identity import User, UserProgress, XpEvent
from app.domain.gamification.xp_table import REPEAT_EVENT_TYPES, Award


@dataclass(frozen=True, slots=True)
class Totals:
    """An account's ``user_progress`` row and its profile timezone offset."""

    id: uuid.UUID
    xp_total: int
    streak_days: int
    last_activity_date: date | None
    timezone_offset_minutes: int | None


class GamificationRepository:
    """XP ledger and totals queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_totals(self, user_id: uuid.UUID) -> Totals:
        """The account's totals, created if missing, locked ``FOR UPDATE`` to the commit."""
        await self._session.execute(
            insert(UserProgress)
            .values(user_id=user_id)
            .on_conflict_do_nothing(index_elements=[UserProgress.user_id])
        )
        statement = (
            select(
                UserProgress.id,
                UserProgress.xp_total,
                UserProgress.streak_days,
                UserProgress.last_activity_date,
                User.timezone_offset_minutes,
            )
            .join(User, User.id == UserProgress.user_id)
            .where(UserProgress.user_id == user_id)
            .with_for_update(of=UserProgress)
        )
        row = (await self._session.execute(statement)).one()
        return Totals(*row)

    async def save_totals(
        self, totals_id: uuid.UUID, *, xp_total: int, streak_days: int, last_activity: date | None
    ) -> None:
        await self._session.execute(
            update(UserProgress)
            .where(UserProgress.id == totals_id)
            .values(xp_total=xp_total, streak_days=streak_days, last_activity_date=last_activity)
        )

    async def insert_award(
        self, user_id: uuid.UUID, award: Award, *, key: str, at: datetime
    ) -> bool:
        """True if the award was stored; False if its key was already in the ledger."""
        statement = (
            insert(XpEvent)
            .values(
                user_id=user_id,
                event_type=award.event_type.value,
                activity_id=award.activity_id,
                xp_amount=award.amount,
                idempotency_key=key,
                created_at=at,
                updated_at=at,
            )
            .on_conflict_do_nothing(index_elements=[XpEvent.user_id, XpEvent.idempotency_key])
            .returning(XpEvent.id)
        )
        return (await self._session.execute(statement)).scalar_one_or_none() is not None

    async def repeat_xp_since(self, user_id: uuid.UUID, since: datetime) -> int:
        """XP earned by repeat awards after ``since``: the rolling cap's usage. No upper
        bound, so a row another instance stamped slightly ahead still counts."""
        statement = select(func.coalesce(func.sum(XpEvent.xp_amount), 0)).where(
            XpEvent.user_id == user_id,
            XpEvent.event_type.in_([t.value for t in REPEAT_EVENT_TYPES]),
            XpEvent.created_at > since,
        )
        return int(await self._session.scalar(statement) or 0)

    async def awarded_at(self, user_id: uuid.UUID, activity_id: str, at: datetime) -> int:
        """XP the transaction that ran at ``at`` awarded for ``activity_id``."""
        statement = select(func.coalesce(func.sum(XpEvent.xp_amount), 0)).where(
            XpEvent.user_id == user_id,
            XpEvent.activity_id == activity_id,
            XpEvent.created_at == at,
        )
        return int(await self._session.scalar(statement) or 0)

    async def summary(self, user_id: uuid.UUID) -> tuple[int, int, date | None, int | None]:
        """``(xp_total, streak_days, last_activity_date, timezone offset)`` without a lock,
        zeros before the first award — one statement."""
        statement = (
            select(
                func.coalesce(UserProgress.xp_total, 0),
                func.coalesce(UserProgress.streak_days, 0),
                UserProgress.last_activity_date,
                User.timezone_offset_minutes,
            )
            .select_from(User)
            .outerjoin(UserProgress, UserProgress.user_id == User.id)
            .where(User.id == user_id)
        )
        xp_total, streak_days, last, offset = (await self._session.execute(statement)).one()
        return int(xp_total), int(streak_days), last, offset

    async def ledger_total(self, user_id: uuid.UUID) -> int:
        """``SUM(xp_event.xp_amount)``: what ``xp_total`` must equal (REQ-XP-003)."""
        statement = select(func.coalesce(func.sum(XpEvent.xp_amount), 0)).where(
            XpEvent.user_id == user_id
        )
        return int(await self._session.scalar(statement) or 0)
