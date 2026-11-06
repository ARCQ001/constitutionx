"""XP awards, totals and streaks — §23 (REQ-XP-003 to REQ-XP-009), REQ-PRG-006.

Deterministic: every value comes from ``app/domain/gamification/xp_table.py`` and
``streak.py``; nothing a client sends is an amount, and no LLM is involved (REQ-XP-009).

A write that can earn XP works inside one ``Rewards`` context, in the caller's
transaction (REQ-XP-005):

1. ``open`` locks the account's ``user_progress`` row (created if missing) and reads the
   application clock once. That reading is the transaction's ``now``: the ledger rows,
   the local day for buckets and the cap, the streak and the progress rows all use it.
2. The caller writes its activity and asks for awards: ``award_first`` (bucket
   ``once``) or ``award_repeat`` (bucket = local ISO date, reduced, under the rolling
   24-hour cap). Each is an ``INSERT ... ON CONFLICT DO NOTHING`` on the ledger key: a key
   already present is a suppressed duplicate, counted in the log as
   ``xp_duplicate_suppressed`` and never an error (REQ-XP-004).
3. ``close`` adds what was awarded to ``xp_total``, advances the streak if there was
   activity, and writes both. The caller then commits: the activity, the ledger rows and
   the totals become visible together, or not at all.

``xp_total`` therefore always equals ``SUM(xp_event.xp_amount)`` (REQ-XP-003):
``reconcile`` reports any difference rather than repairing it, since a difference means
a write bypassed this service.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.gamification import xp_table
from app.domain.gamification.streak import Streak, advance, current_streak, local_day
from app.domain.gamification.xp_table import Activity, Award
from app.repositories.gamification_repo import GamificationRepository, Totals
from app.schemas.progress import GamificationSummary

_log = logging.getLogger("app.gamification")

#: The repeat cap's window: rolling server time, immune to profile offset edits.
REPEAT_WINDOW = timedelta(hours=24)


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class Rewards:
    """One transaction's reward context. Built only by ``GamificationService.open``."""

    user_id: uuid.UUID
    now: datetime
    totals: Totals
    awarded: int = 0
    active: bool = False


@dataclass(frozen=True, slots=True)
class Outcome:
    xp_awarded: int
    xp_total: int
    streak_days: int


class GamificationService:
    """Awards and totals over one request's repository."""

    def __init__(
        self, repo: GamificationRepository, *, clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self._repo = repo
        self._clock = clock

    async def open(self, user_id: uuid.UUID) -> Rewards:
        """Lock the account's totals and fix the transaction's clock reading."""
        totals = await self._repo.lock_totals(user_id)
        return Rewards(user_id=user_id, now=self._clock(), totals=totals)

    async def award_first(
        self, rewards: Rewards, activity: Activity, content_id: uuid.UUID, *, correct: int = 0
    ) -> None:
        """The full award for a first completion; once per activity, ever."""
        rewards.active = True
        await self._insert(rewards, xp_table.first_award(activity, content_id, correct=correct))

    async def award_repeat(
        self, rewards: Rewards, activity: Activity, content_id: uuid.UUID
    ) -> None:
        """The reduced award for completing again: once per activity per local day, and
        nothing once the rolling 24-hour repeat cap is used up (see ``xp_table``)."""
        rewards.active = True
        used = await self._repo.repeat_xp_since(rewards.user_id, rewards.now - REPEAT_WINDOW)
        day = local_day(rewards.now, rewards.totals.timezone_offset_minutes)
        award = xp_table.repeat_award(activity, content_id, local_day=day, repeat_xp_today=used)
        if award is not None:
            await self._insert(rewards, award)

    async def _insert(self, rewards: Rewards, award: Award) -> None:
        key = xp_table.ledger_key(rewards.user_id, award)
        if await self._repo.insert_award(rewards.user_id, award, key=key, at=rewards.now):
            rewards.awarded += award.amount
        else:
            _log.info("xp_duplicate_suppressed")  # REQ-OBS-004's counter, as a log event

    @staticmethod
    def mark_activity(rewards: Rewards) -> None:
        """Something changed for the user today: the streak counts it."""
        rewards.active = True

    async def close(self, rewards: Rewards) -> Outcome:
        """Write the new total and streak; nothing if there was no activity."""
        totals = rewards.totals
        streak = Streak(totals.streak_days, totals.last_activity_date)
        day = local_day(rewards.now, totals.timezone_offset_minutes)
        if rewards.active:
            streak = advance(streak, day)
        xp_total = totals.xp_total + rewards.awarded
        if rewards.active or rewards.awarded:
            await self._repo.save_totals(
                totals.id,
                xp_total=xp_total,
                streak_days=streak.days,
                last_activity=streak.last_activity_date,
            )
        return Outcome(rewards.awarded, xp_total, current_streak(streak, day))

    async def summary(self, user_id: uuid.UUID) -> GamificationSummary:
        """The total and the streak as shown today; zeros before any activity."""
        xp_total, days, last, offset = await self._repo.summary(user_id)
        today = local_day(self._clock(), offset)
        shown = current_streak(Streak(days, last), today)
        return GamificationSummary(
            xp_total=xp_total,
            streak_days=shown,
            last_activity_date=None if last is None else last.isoformat(),
        )

    async def awarded_at(self, user_id: uuid.UUID, activity_id: str, at: datetime) -> int:
        """What the transaction that ran at ``at`` earned for ``activity_id``."""
        return await self._repo.awarded_at(user_id, activity_id, at)

    async def reconcile(self, user_id: uuid.UUID) -> int:
        """``SUM(xp_event) - xp_total``: zero unless a write bypassed this service."""
        xp_total, _, _, _ = await self._repo.summary(user_id)
        difference = await self._repo.ledger_total(user_id) - xp_total
        if difference:
            _log.error("xp_reconciliation_mismatch")
        return difference
