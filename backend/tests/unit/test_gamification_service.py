"""Awards, totals and streaks — REQ-XP-003 to REQ-XP-006, REQ-PRG-006; no database."""

from __future__ import annotations

import logging
import uuid
from datetime import date, timedelta

import pytest

from app.domain.gamification.xp_table import (
    FIRST_AWARD,
    QUIZ_CORRECT_ANSWER_BONUS,
    REPEAT_AWARD,
    REPEAT_DAILY_CAP,
    Activity,
)
from app.services.gamification_service import GamificationService
from tests.unit.reward_fakes import NOW, FakeGamificationRepo

USER = uuid.UUID(int=1)
CONTENT = uuid.UUID(int=2)


def _service(repo: FakeGamificationRepo, now: object = NOW) -> GamificationService:
    return GamificationService(repo, clock=lambda: now)  # type: ignore[arg-type, return-value]


async def test_a_first_award_adds_to_the_total_and_starts_a_streak() -> None:
    repo = FakeGamificationRepo()
    service = _service(repo)

    rewards = await service.open(USER)
    await service.award_first(rewards, Activity.LESSON, CONTENT)
    outcome = await service.close(rewards)

    assert outcome.xp_awarded == outcome.xp_total == FIRST_AWARD[Activity.LESSON]
    assert outcome.streak_days == 1
    assert (repo.xp_total, repo.streak_days, repo.last_activity_date) == (
        FIRST_AWARD[Activity.LESSON],
        1,
        NOW.date(),
    )
    assert repo.ledger[0].at == NOW  # the transaction's own clock reading


async def test_a_duplicate_award_is_suppressed_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    repo = FakeGamificationRepo()
    service = _service(repo)
    first = await service.open(USER)
    await service.award_first(first, Activity.ARTICLE, CONTENT)
    await service.close(first)

    again = await service.open(USER)
    with caplog.at_level(logging.INFO, logger="app.gamification"):
        await service.award_first(again, Activity.ARTICLE, CONTENT)
    outcome = await service.close(again)

    assert outcome.xp_awarded == 0
    assert repo.xp_total == FIRST_AWARD[Activity.ARTICLE] == await repo.ledger_total(USER)
    assert "xp_duplicate_suppressed" in [r.getMessage() for r in caplog.records]


async def test_a_quiz_first_award_counts_correct_answers() -> None:
    repo = FakeGamificationRepo()
    service = _service(repo)

    rewards = await service.open(USER)
    await service.award_first(rewards, Activity.QUIZ, CONTENT, correct=3)
    outcome = await service.close(rewards)

    assert outcome.xp_awarded == FIRST_AWARD[Activity.QUIZ] + 3 * QUIZ_CORRECT_ANSWER_BONUS


async def test_repeats_earn_once_per_activity_per_day_under_the_daily_cap() -> None:
    repo = FakeGamificationRepo()
    service = _service(repo)
    earned = []
    contents = [uuid.UUID(int=n) for n in range(100, 100 + REPEAT_DAILY_CAP + 2)]
    for content in [*contents, contents[0]]:  # the last repeats an activity: same key
        rewards = await service.open(USER)
        await service.award_repeat(rewards, Activity.ARTICLE, content)
        earned.append((await service.close(rewards)).xp_awarded)

    assert sum(earned) == REPEAT_DAILY_CAP
    assert all(0 <= e <= REPEAT_AWARD[Activity.ARTICLE] for e in earned)
    assert earned[-1] == 0
    assert repo.xp_total == await repo.ledger_total(USER)


async def test_the_cap_resets_on_the_next_local_day() -> None:
    repo = FakeGamificationRepo()
    for n in range(REPEAT_DAILY_CAP):
        service = _service(repo)
        rewards = await service.open(USER)
        await service.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=n))
        await service.close(rewards)

    tomorrow = _service(repo, NOW + timedelta(days=1))
    rewards = await tomorrow.open(USER)
    await tomorrow.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=0))
    outcome = await tomorrow.close(rewards)

    assert outcome.xp_awarded == REPEAT_AWARD[Activity.LESSON]
    assert outcome.streak_days == 2


async def test_editing_the_timezone_cannot_reopen_the_repeat_cap() -> None:
    """The cap is a rolling 24 hours of server time. Moving the offset from UTC−12 to
    UTC+14 jumps the local date forward, but the allowance already used still counts."""
    repo = FakeGamificationRepo(offset=-720)
    service = _service(repo)
    for n in range(REPEAT_DAILY_CAP):
        rewards = await service.open(USER)
        await service.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=n))
        await service.close(rewards)

    repo.offset = 840  # another local date, at the same instant
    later = _service(repo, NOW + timedelta(minutes=1))
    rewards = await later.open(USER)
    await later.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=999))

    assert (await later.close(rewards)).xp_awarded == 0
    assert sum(r.award.amount for r in repo.ledger) == REPEAT_DAILY_CAP


async def test_the_cap_reopens_24_hours_after_the_awards() -> None:
    repo = FakeGamificationRepo()
    for n in range(REPEAT_DAILY_CAP):
        service = _service(repo)
        rewards = await service.open(USER)
        await service.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=n))
        await service.close(rewards)

    almost = _service(repo, NOW + timedelta(hours=23, minutes=59))
    rewards = await almost.open(USER)
    await almost.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=500))
    assert (await almost.close(rewards)).xp_awarded == 0

    after = _service(repo, NOW + timedelta(hours=24, seconds=1))
    rewards = await after.open(USER)
    await after.award_repeat(rewards, Activity.LESSON, uuid.UUID(int=501))
    assert (await after.close(rewards)).xp_awarded == REPEAT_AWARD[Activity.LESSON]


async def test_no_activity_writes_nothing() -> None:
    repo = FakeGamificationRepo(xp_total=40, streak_days=3, last_activity_date=NOW.date())
    service = _service(repo)

    outcome = await service.close(await service.open(USER))

    assert repo.saves == 0
    assert (outcome.xp_awarded, outcome.xp_total, outcome.streak_days) == (0, 40, 3)


async def test_activity_without_xp_still_counts_for_the_streak() -> None:
    repo = FakeGamificationRepo(streak_days=4, last_activity_date=NOW.date() - timedelta(days=1))
    service = _service(repo)
    rewards = await service.open(USER)
    service.mark_activity(rewards)

    outcome = await service.close(rewards)

    assert (outcome.xp_awarded, outcome.streak_days, repo.streak_days) == (0, 5, 5)


async def test_the_summary_shows_a_lapsed_streak_as_zero() -> None:
    repo = FakeGamificationRepo(xp_total=75, streak_days=6, last_activity_date=date(2026, 10, 9))

    summary = await _service(repo).summary(USER)

    assert summary.model_dump() == {
        "xp_total": 75,
        "streak_days": 0,
        "last_activity_date": "2026-10-09",
    }


async def test_reconcile_reports_a_total_that_bypassed_the_ledger(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repo = FakeGamificationRepo()
    service = _service(repo)
    rewards = await service.open(USER)
    await service.award_first(rewards, Activity.ARTICLE, CONTENT)
    await service.close(rewards)
    assert await service.reconcile(USER) == 0

    repo.xp_total += 3  # a write that did not go through the ledger
    with caplog.at_level(logging.ERROR, logger="app.gamification"):
        assert await service.reconcile(USER) == -3
    assert "xp_reconciliation_mismatch" in [r.getMessage() for r in caplog.records]
