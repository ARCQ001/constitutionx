"""Role Play domain — §19: state machine (REQ-RP-003 to 008) and scoring (REQ-RP-011/012)."""

from __future__ import annotations

import uuid

import pytest

from app.domain.role_play.scoring_rubric import (
    MAX_DELTA,
    MAX_STEPS,
    MIN_DELTA,
    SCORE_MEANING,
    delta_problem,
    score_bounds,
    session_score,
)
from app.domain.role_play.state_machine import (
    Accepted,
    Defect,
    Node,
    Option,
    Outcome,
    OutcomeStatus,
    Refused,
    Session,
    SessionStatus,
    decide,
)

SCENARIO, OTHER = uuid.UUID(int=1), uuid.UUID(int=2)
START = Node(uuid.UUID(int=10), SCENARIO, is_terminal=False)
MIDDLE = Node(uuid.UUID(int=11), SCENARIO, is_terminal=False)
END = Node(uuid.UUID(int=12), SCENARIO, is_terminal=True)
ELSEWHERE = Node(uuid.UUID(int=13), OTHER, is_terminal=False)
CHOICE = Option(uuid.UUID(int=20), START.id)


def active(**changes: object) -> Session:
    fields: dict[str, object] = {
        "scenario_id": SCENARIO,
        "current_node_id": START.id,
        "status": SessionStatus.ACTIVE,
        "steps_taken": 0,
    }
    return Session(**{**fields, **changes})  # type: ignore[arg-type]


def outcome(next_node: Node | None, status: OutcomeStatus = OutcomeStatus.PERMITTED) -> Outcome:
    return Outcome(CHOICE.id, status, 3, None if next_node is None else next_node.id)


def test_an_option_of_the_current_node_moves_to_its_next_node() -> None:
    result = decide(active(), START, CHOICE, outcome(MIDDLE), MIDDLE)
    assert result == Accepted(OutcomeStatus.PERMITTED, 3, MIDDLE.id, completes=False)


def test_reaching_a_terminal_node_or_no_next_node_completes_the_session() -> None:
    assert decide(active(), START, CHOICE, outcome(END), END) == Accepted(
        OutcomeStatus.PERMITTED, 3, END.id, completes=True
    )
    assert decide(active(), START, CHOICE, outcome(None), None) == Accepted(
        OutcomeStatus.PERMITTED, 3, None, completes=True
    )


def test_a_prohibited_choice_is_an_accepted_educational_step() -> None:
    result = decide(active(), START, CHOICE, outcome(MIDDLE, OutcomeStatus.PROHIBITED), MIDDLE)
    assert isinstance(result, Accepted) and result.status is OutcomeStatus.PROHIBITED


@pytest.mark.parametrize("status", [SessionStatus.COMPLETED, SessionStatus.ABANDONED])
def test_a_finished_session_refuses_decisions(status: SessionStatus) -> None:
    result = decide(active(status=status), START, CHOICE, outcome(MIDDLE), MIDDLE)
    assert isinstance(result, Refused)


def test_an_option_of_another_node_is_refused() -> None:
    other = Option(uuid.UUID(int=21), MIDDLE.id)
    assert isinstance(decide(active(), START, other, outcome(MIDDLE), MIDDLE), Refused)
    assert isinstance(decide(active(), START, None, None, None), Refused)


def test_the_decision_limit_refuses_one_more_step() -> None:
    result = decide(active(steps_taken=MAX_STEPS), START, CHOICE, outcome(MIDDLE), MIDDLE)
    assert isinstance(result, Refused)


@pytest.mark.parametrize(
    ("session", "current", "result_next"),
    [
        (active(current_node_id=None), START, MIDDLE),
        (active(), ELSEWHERE, MIDDLE),
        (active(current_node_id=END.id), END, MIDDLE),
        (active(), START, ELSEWHERE),
    ],
    ids=["no-current-node", "node-of-other-scenario", "terminal-current", "next-in-other-scenario"],
)
def test_broken_content_is_a_defect_never_a_step(
    session: Session, current: Node, result_next: Node
) -> None:
    option = Option(CHOICE.id, current.id)
    assert isinstance(decide(session, current, option, outcome(result_next), result_next), Defect)


def test_a_missing_outcome_or_next_node_is_a_defect() -> None:
    assert isinstance(decide(active(), START, CHOICE, None, None), Defect)
    assert isinstance(decide(active(), START, CHOICE, outcome(MIDDLE), None), Defect)


def test_the_score_is_the_sum_of_bounded_deltas() -> None:
    assert session_score([3, -2, 10, 0]) == 11
    assert session_score([]) == 0
    assert delta_problem(MAX_DELTA) is None and delta_problem(MIN_DELTA) is None
    assert delta_problem(MAX_DELTA + 1) and delta_problem(MIN_DELTA - 1)
    assert delta_problem(True) and delta_problem(1.5)  # type: ignore[arg-type]
    assert score_bounds() == (MIN_DELTA * MAX_STEPS, MAX_DELTA * MAX_STEPS)
    assert "not a legal or moral judgement" in SCORE_MEANING
