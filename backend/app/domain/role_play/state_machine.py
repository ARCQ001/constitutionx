"""The Role Play decision state machine — §19.1, REQ-RP-003 to REQ-RP-008.

Pure: it decides from plain values what one decision does, and the service persists that in
one transaction (REQ-RP-008: the server's state is the only authority).

- A decision is accepted only in an ``active`` session (REQ-RP-005), only for an option of the
  session's current node (REQ-RP-004 → ``CONFLICT_INVALID_TRANSITION``), and only while the
  session has room for another step (``scoring_rubric.MAX_STEPS``).
- The current node must belong to the session's scenario (REQ-RP-003), and an outcome's next
  node to the same scenario (REQ-RP-001). Either failing is a content-integrity defect, not a
  user error.
- The outcome is the option's own (one per option, ``decision_outcome.option_id`` UNIQUE).
  Its status, explanation, consequence, citations and delta are content; nothing here invents
  them. A ``prohibited`` outcome is an accepted, educational step (REQ-RP-007).
- The session completes when the outcome leads nowhere (``next_node_id`` null) or to a terminal
  node. Completion is what earns XP — once, through the XP ledger (REQ-RP-013); the score never
  does.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum

from app.domain.role_play.scoring_rubric import MAX_STEPS


class SessionStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class OutcomeStatus(StrEnum):
    PERMITTED = "permitted"
    PROHIBITED = "prohibited"
    CONDITIONAL = "conditional"


@dataclass(frozen=True, slots=True)
class Session:
    scenario_id: uuid.UUID
    current_node_id: uuid.UUID | None
    status: SessionStatus
    steps_taken: int


@dataclass(frozen=True, slots=True)
class Node:
    id: uuid.UUID
    scenario_id: uuid.UUID
    is_terminal: bool


@dataclass(frozen=True, slots=True)
class Option:
    id: uuid.UUID
    node_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class Outcome:
    option_id: uuid.UUID
    status: OutcomeStatus
    score_delta: int
    next_node_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class Accepted:
    """The decision is taken: the step to record and where the session goes."""

    status: OutcomeStatus
    score_delta: int
    next_node_id: uuid.UUID | None
    completes: bool


@dataclass(frozen=True, slots=True)
class Refused:
    """The user's decision cannot be taken now (409 ``CONFLICT_INVALID_TRANSITION``)."""

    reason: str


@dataclass(frozen=True, slots=True)
class Defect:
    """The stored content breaks an invariant; nothing is written (500, logged by code only)."""

    reason: str


Decision = Accepted | Refused | Defect


def _position_defect(session: Session, current: Node | None) -> Defect | None:
    """An active session must stand on a non-terminal node of its own scenario (REQ-RP-003)."""
    if session.current_node_id is None or current is None:
        return Defect("an active session has no current node")
    if current.id != session.current_node_id or current.scenario_id != session.scenario_id:
        return Defect("the current node is not in the session's scenario (REQ-RP-003)")
    if current.is_terminal:
        return Defect("an active session stands on a terminal node")
    return None


def decide(
    session: Session,
    current: Node | None,
    option: Option | None,
    outcome: Outcome | None,
    next_node: Node | None,
) -> Decision:
    """What taking ``option`` does in ``session`` (all values as stored, read under lock)."""
    if session.status is not SessionStatus.ACTIVE:
        return Refused(f"the session is {session.status.value}; it takes no more decisions")
    if (defect := _position_defect(session, current)) is not None:
        return defect
    assert current is not None  # _position_defect guarantees it
    if option is None or option.node_id != current.id:
        return Refused("the option is not one of the current node's options (REQ-RP-004)")
    if session.steps_taken >= MAX_STEPS:
        return Refused("the session has reached its decision limit")
    if outcome is None or outcome.option_id != option.id:
        return Defect("the option has no outcome")
    if outcome.next_node_id is None:
        return Accepted(outcome.status, outcome.score_delta, None, completes=True)
    if next_node is None or next_node.id != outcome.next_node_id:
        return Defect("the outcome leads to a node that does not exist")
    if next_node.scenario_id != session.scenario_id:
        return Defect("the outcome leads to a node of another scenario (REQ-RP-001)")
    return Accepted(
        outcome.status, outcome.score_delta, next_node.id, completes=next_node.is_terminal
    )
