"""The streak rule — REQ-PRG-006: computed in one place, from ``last_activity_date``
and the profile's ``timezone_offset_minutes``.

A day is the user's local calendar day: the server's clock (never the client's) plus
the profile offset. Activity is counted on the day the server records it, so an event
queued offline counts on the day it reaches the server.

- No earlier activity, or a gap of more than one day: the streak restarts at 1.
- Activity the day after the last: the streak grows by one.
- Activity on the same day, or on a day *before* the last (the offset moved
  backwards): nothing changes; a streak never shrinks because a clock moved.

``current_streak`` is what a reader is shown: a streak whose last day is neither today
nor yesterday has lapsed, so it reads 0 without anything being written.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

#: The profile offset's bounds (ADR 0011, Fields): UTC−12:00 to UTC+14:00.
MIN_OFFSET_MINUTES = -720
MAX_OFFSET_MINUTES = 840


@dataclass(frozen=True, slots=True)
class Streak:
    days: int
    last_activity_date: date | None


def local_day(now: datetime, offset_minutes: int | None) -> date:
    """The user's calendar day at the aware instant ``now``. NULL is UTC (§10 default 0)."""
    if now.tzinfo is None:
        raise ValueError("the server clock must be timezone-aware")
    offset = 0 if offset_minutes is None else offset_minutes
    if not MIN_OFFSET_MINUTES <= offset <= MAX_OFFSET_MINUTES:
        raise ValueError("timezone offset out of range")
    return (now + timedelta(minutes=offset)).date()


def advance(streak: Streak, today: date) -> Streak:
    """The streak after activity on ``today``."""
    last = streak.last_activity_date
    if last is None:
        return Streak(1, today)
    if last >= today:
        return streak
    if last == today - timedelta(days=1):
        return Streak(streak.days + 1, today)
    return Streak(1, today)


def current_streak(streak: Streak, today: date) -> int:
    """The streak as shown on ``today``: 0 once a whole local day has passed without
    activity."""
    last = streak.last_activity_date
    if last is None or last < today - timedelta(days=1):
        return 0
    return streak.days
