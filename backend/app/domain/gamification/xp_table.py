"""Every XP value — REQ-XP-007; the ledger key — REQ-XP-004; repeats — REQ-XP-006.

No XP number appears anywhere else: services, routes and tests read this module.

**The numbers below were decided on 2026-10-12 under the owner's delegated authority**
(§41.4 item 3): §23 fixes the rules (a ledger, one key formula, reduced and capped
repeats) but no value. Changing them changes no code. ``level`` has no formula in the
specification and is not computed.

The rules this module encodes:

- A first completion earns its full award once per activity, ever: the ledger bucket is
  ``"once"``.
- A completion of something already completed is a *repeat*: a reduced award, at most
  once per activity per local day (the bucket is that ISO date), and at most
  ``REPEAT_DAILY_CAP`` in all repeat awards in any rolling 24 hours of server time.
  The cap is not a calendar day: the profile's timezone offset can be edited, and a
  calendar window would reopen the allowance each time the local date moved.
- A quiz's first attempt earns a base award plus a bonus per correct answer, computed
  from the server's own grading (REQ-QZ-003); a retake is a repeat.
- Starting something earns nothing.

Role Play session score is not XP (§19.3) and nothing here reads it. A completed Role Play
session earns XP once per user per scenario (owner decision D2, 2026-10-17, ADR 0015), keyed
to the scenario's first version so a corrected version never awards the same user again;
there is no repeat award.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Activity(StrEnum):
    """What earns XP. Only activities whose content is served today are listed:
    visual modules, videos, scenarios and role play are added with their modules."""

    ARTICLE = "article"
    LESSON = "learn_module"
    QUIZ = "quiz"
    ROLE_PLAY = "role_play_scenario"  # ADR 0015 (D2)


class XpEventType(StrEnum):
    """``xp_event.event_type``: one first-completion and one repeat type per activity."""

    ARTICLE_EXPLORED = "article_explored"
    ARTICLE_REVISITED = "article_revisited"
    LESSON_COMPLETED = "lesson_completed"
    LESSON_REVISITED = "lesson_revisited"
    QUIZ_COMPLETED = "quiz_completed"
    QUIZ_RETAKEN = "quiz_retaken"
    ROLE_PLAY_COMPLETED = "role_play_completed"  # ADR 0015 (D2): first completion only


FIRST_EVENT: dict[Activity, XpEventType] = {
    Activity.ARTICLE: XpEventType.ARTICLE_EXPLORED,
    Activity.LESSON: XpEventType.LESSON_COMPLETED,
    Activity.QUIZ: XpEventType.QUIZ_COMPLETED,
    Activity.ROLE_PLAY: XpEventType.ROLE_PLAY_COMPLETED,
}
REPEAT_EVENT: dict[Activity, XpEventType] = {
    Activity.ARTICLE: XpEventType.ARTICLE_REVISITED,
    Activity.LESSON: XpEventType.LESSON_REVISITED,
    Activity.QUIZ: XpEventType.QUIZ_RETAKEN,
}
REPEAT_EVENT_TYPES = frozenset(REPEAT_EVENT.values())

# Decided 2026-10-12 under the owner's delegated authority (§41.4 item 3).
FIRST_AWARD: dict[Activity, int] = {
    Activity.ARTICLE: 5,
    Activity.LESSON: 20,
    Activity.QUIZ: 10,  # plus QUIZ_CORRECT_ANSWER_BONUS per correct answer
    Activity.ROLE_PLAY: 15,  # owner decision D2, 2026-10-17 (ADR 0015); no repeat award
}
QUIZ_CORRECT_ANSWER_BONUS = 2
REPEAT_AWARD: dict[Activity, int] = {
    Activity.ARTICLE: 1,
    Activity.LESSON: 2,
    Activity.QUIZ: 2,
}
REPEAT_DAILY_CAP = 10

#: The bucket of a one-time event (REQ-XP-004).
ONCE = "once"


@dataclass(frozen=True, slots=True)
class Award:
    """One ledger row to attempt: inserting it twice awards it once."""

    event_type: XpEventType
    activity_id: str
    amount: int
    bucket: str

    @property
    def is_repeat(self) -> bool:
        return self.event_type in REPEAT_EVENT_TYPES


def activity_id(activity: Activity, content_id: uuid.UUID) -> str:
    """``xp_event.activity_id``: the activity and the content it is about."""
    return f"{activity.value}:{content_id}"


def ledger_key(user_id: uuid.UUID, award: Award) -> str:
    """REQ-XP-004: ``sha256(f"{user_id}:{event_type}:{activity_id}:{bucket}")``, hex."""
    raw = f"{user_id}:{award.event_type.value}:{award.activity_id}:{award.bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def first_award(activity: Activity, content_id: uuid.UUID, *, correct: int = 0) -> Award:
    """The full award for completing ``content_id`` for the first time."""
    amount = FIRST_AWARD[activity]
    if activity is Activity.QUIZ:
        if correct < 0:
            raise ValueError("a correct-answer count is never negative")
        amount += QUIZ_CORRECT_ANSWER_BONUS * correct
    return Award(FIRST_EVENT[activity], activity_id(activity, content_id), amount, ONCE)


def repeat_award(
    activity: Activity, content_id: uuid.UUID, *, local_day: date, repeat_xp_today: int
) -> Award | None:
    """The reduced award for completing ``content_id`` again on ``local_day``, or None
    once ``REPEAT_DAILY_CAP`` is reached. ``repeat_xp_today`` is what repeat awards have
    earned in the last 24 hours; the award is cut to what the cap leaves."""
    left = REPEAT_DAILY_CAP - max(repeat_xp_today, 0)
    amount = min(REPEAT_AWARD[activity], left)
    if amount <= 0:
        return None
    return Award(
        REPEAT_EVENT[activity], activity_id(activity, content_id), amount, local_day.isoformat()
    )
