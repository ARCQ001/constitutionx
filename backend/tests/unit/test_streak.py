"""The streak rule — REQ-PRG-006: one place, the server clock and the profile offset."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.domain.gamification.streak import (
    MAX_OFFSET_MINUTES,
    MIN_OFFSET_MINUTES,
    Streak,
    advance,
    current_streak,
    local_day,
)

DAY = date(2026, 10, 12)


@pytest.mark.parametrize(
    ("instant", "offset", "expected"),
    [
        (datetime(2026, 10, 12, 18, 29, 59, tzinfo=UTC), 330, date(2026, 10, 12)),  # IST 23:59:59
        (datetime(2026, 10, 12, 18, 30, tzinfo=UTC), 330, date(2026, 10, 13)),  # IST midnight
        (datetime(2026, 10, 12, 11, 59, tzinfo=UTC), MIN_OFFSET_MINUTES, date(2026, 10, 11)),
        (datetime(2026, 10, 12, 10, 0, tzinfo=UTC), MAX_OFFSET_MINUTES, date(2026, 10, 13)),
        (datetime(2026, 10, 12, 23, 59, tzinfo=UTC), None, date(2026, 10, 12)),  # NULL is UTC
    ],
)
def test_the_local_day_is_the_server_instant_plus_the_profile_offset(
    instant: datetime, offset: int | None, expected: date
) -> None:
    assert local_day(instant, offset) == expected


def test_a_naive_clock_is_refused() -> None:
    with pytest.raises(ValueError):
        local_day(datetime(2026, 10, 12, 12, 0), 0)  # noqa: DTZ001 - the point of the test


@pytest.mark.parametrize("offset", [MIN_OFFSET_MINUTES - 1, MAX_OFFSET_MINUTES + 1])
def test_an_offset_out_of_range_is_refused(offset: int) -> None:
    with pytest.raises(ValueError):
        local_day(datetime(2026, 10, 12, tzinfo=UTC), offset)


def test_first_activity_starts_a_streak_of_one() -> None:
    assert advance(Streak(0, None), DAY) == Streak(1, DAY)


def test_activity_the_next_day_grows_the_streak() -> None:
    assert advance(Streak(4, date(2026, 10, 11)), DAY) == Streak(5, DAY)


def test_more_activity_the_same_day_changes_nothing() -> None:
    assert advance(Streak(4, DAY), DAY) == Streak(4, DAY)


def test_a_missed_day_restarts_the_streak() -> None:
    assert advance(Streak(9, date(2026, 10, 10)), DAY) == Streak(1, DAY)


def test_a_day_before_the_last_never_shrinks_the_streak() -> None:
    """The offset moved westwards: the local day went back. Nothing is lost."""
    assert advance(Streak(3, date(2026, 10, 13)), DAY) == Streak(3, date(2026, 10, 13))


@pytest.mark.parametrize(
    ("last", "shown"),
    [(DAY, 6), (date(2026, 10, 11), 6), (date(2026, 10, 10), 0), (None, 0)],
)
def test_a_streak_reads_zero_once_a_whole_day_passed(last: date | None, shown: int) -> None:
    assert current_streak(Streak(6, last), DAY) == shown
