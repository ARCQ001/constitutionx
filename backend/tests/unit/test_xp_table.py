"""The XP table — REQ-XP-004, REQ-XP-006, REQ-XP-007. Values are read from the table,
never restated, so the proposed numbers can change without touching these tests."""

from __future__ import annotations

import hashlib
import uuid
from datetime import date

import pytest

from app.domain.gamification import xp_table
from app.domain.gamification.xp_table import (
    FIRST_AWARD,
    ONCE,
    QUIZ_CORRECT_ANSWER_BONUS,
    REPEAT_AWARD,
    REPEAT_DAILY_CAP,
    Activity,
    XpEventType,
)

USER = uuid.UUID("00000000-0000-4000-8000-000000000001")
CONTENT = uuid.UUID("00000000-0000-4000-8000-0000000000aa")
DAY = date(2026, 10, 12)


def test_every_activity_has_a_positive_first_and_a_smaller_positive_repeat_award() -> None:
    """REQ-XP-006: a repeat never earns the full award again. ``xp_amount > 0`` (§10.1).
    Role Play has no repeat award at all (owner decision D2, ADR 0015)."""
    for activity in Activity:
        assert FIRST_AWARD[activity] > 0
        if activity is Activity.ROLE_PLAY:
            assert activity not in REPEAT_AWARD
            continue
        assert 0 < REPEAT_AWARD[activity] < FIRST_AWARD[activity]
    assert max(REPEAT_AWARD.values()) <= REPEAT_DAILY_CAP


def test_the_ledger_key_is_the_req_xp_004_formula() -> None:
    award = xp_table.first_award(Activity.ARTICLE, CONTENT)
    raw = f"{USER}:article_explored:article:{CONTENT}:once"

    assert xp_table.ledger_key(USER, award) == hashlib.sha256(raw.encode()).hexdigest()


def test_a_first_award_is_bucketed_once_and_names_its_activity() -> None:
    award = xp_table.first_award(Activity.LESSON, CONTENT)

    assert award.bucket == ONCE
    assert award.event_type is XpEventType.LESSON_COMPLETED
    assert award.activity_id == f"learn_module:{CONTENT}"
    assert award.amount == FIRST_AWARD[Activity.LESSON]
    assert not award.is_repeat


def test_the_same_first_completion_always_has_the_same_key() -> None:
    one = xp_table.ledger_key(USER, xp_table.first_award(Activity.ARTICLE, CONTENT))
    two = xp_table.ledger_key(USER, xp_table.first_award(Activity.ARTICLE, CONTENT))
    other_user = xp_table.ledger_key(uuid.uuid4(), xp_table.first_award(Activity.ARTICLE, CONTENT))

    assert one == two
    assert other_user != one


@pytest.mark.parametrize("correct", [0, 1, 7])
def test_a_quiz_first_award_adds_the_bonus_per_correct_answer(correct: int) -> None:
    award = xp_table.first_award(Activity.QUIZ, CONTENT, correct=correct)

    assert award.amount == FIRST_AWARD[Activity.QUIZ] + QUIZ_CORRECT_ANSWER_BONUS * correct
    assert award.event_type is XpEventType.QUIZ_COMPLETED


def test_a_negative_correct_count_is_refused() -> None:
    with pytest.raises(ValueError):
        xp_table.first_award(Activity.QUIZ, CONTENT, correct=-1)


def test_the_bonus_is_only_for_quizzes() -> None:
    assert (
        xp_table.first_award(Activity.ARTICLE, CONTENT, correct=5).amount
        == FIRST_AWARD[Activity.ARTICLE]
    )


def test_a_repeat_is_bucketed_by_local_day() -> None:
    award = xp_table.repeat_award(Activity.QUIZ, CONTENT, local_day=DAY, repeat_xp_today=0)

    assert award is not None
    assert award.bucket == "2026-10-12"
    assert award.event_type is XpEventType.QUIZ_RETAKEN
    assert award.is_repeat
    assert award.amount == REPEAT_AWARD[Activity.QUIZ]


def test_a_repeat_the_next_day_has_another_key() -> None:
    today = xp_table.repeat_award(Activity.ARTICLE, CONTENT, local_day=DAY, repeat_xp_today=0)
    tomorrow = xp_table.repeat_award(
        Activity.ARTICLE, CONTENT, local_day=date(2026, 10, 13), repeat_xp_today=0
    )

    assert today is not None and tomorrow is not None
    assert xp_table.ledger_key(USER, today) != xp_table.ledger_key(USER, tomorrow)


def test_a_repeat_is_cut_to_what_the_daily_cap_leaves() -> None:
    award = xp_table.repeat_award(
        Activity.LESSON, CONTENT, local_day=DAY, repeat_xp_today=REPEAT_DAILY_CAP - 1
    )

    assert award is not None
    assert award.amount == 1


@pytest.mark.parametrize("used", [REPEAT_DAILY_CAP, REPEAT_DAILY_CAP + 5])
def test_no_repeat_award_once_the_daily_cap_is_used(used: int) -> None:
    assert (
        xp_table.repeat_award(Activity.LESSON, CONTENT, local_day=DAY, repeat_xp_today=used) is None
    )


def test_first_and_repeat_event_types_never_overlap() -> None:
    assert set(xp_table.FIRST_EVENT.values()).isdisjoint(xp_table.REPEAT_EVENT_TYPES)
    assert set(XpEventType) == set(xp_table.FIRST_EVENT.values()) | xp_table.REPEAT_EVENT_TYPES
