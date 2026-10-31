"""Role Play session score — REQ-RP-011, REQ-RP-012, REQ-RP-014, REQ-RP-015.

A session's score is the deterministic sum of the ``score_delta`` of every decision it took,
recomputable from ``role_play_step`` alone (REQ-RP-012). The deltas are content, read from
``decision_outcome``; this module only bounds and sums them. The LLM never touches a delta
(REQ-RP-014), and the score is never XP: XP comes from ``domain/gamification/xp_table.py``.

The rubric is versioned: a change to the bounds is a new ``RUBRIC_VERSION``.
"""

from __future__ import annotations

from collections.abc import Iterable

RUBRIC_VERSION = "1"

#: Bounds on one outcome's ``score_delta``. Content outside them is refused when loaded.
MIN_DELTA = -10
MAX_DELTA = 10

#: Bound on decisions in one session, so a score is bounded too.
MAX_STEPS = 50

#: REQ-RP-015: what the score measures, said wherever it is shown.
SCORE_MEANING = (
    "This score reflects constitutional reasoning within this simulation. "
    "It is not a legal or moral judgement."
)


def delta_problem(delta: int) -> str | None:
    """Why ``delta`` cannot be an outcome's score delta; ``None`` if it can."""
    if isinstance(delta, bool) or not isinstance(delta, int):
        return "score_delta must be an integer"
    if not MIN_DELTA <= delta <= MAX_DELTA:
        return f"score_delta must be between {MIN_DELTA} and {MAX_DELTA}"
    return None


def session_score(deltas: Iterable[int]) -> int:
    """The score of a session: the sum of its steps' deltas (REQ-RP-012)."""
    return sum(deltas)


def score_bounds() -> tuple[int, int]:
    """The lowest and highest score a session can reach under this rubric."""
    return MIN_DELTA * MAX_STEPS, MAX_DELTA * MAX_STEPS
