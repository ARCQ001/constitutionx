"""Role Play request and response models — §9.7 role-play endpoints, §19, ADR 0015.

Every response says the experience is an educational simulation (REQ-RP-009) and what the
score means (REQ-RP-015). A node's options carry their title and action only: an option's
outcome — status, explanation, consequence, citations, score delta — is revealed only after
it is chosen. A decision's result is rebuilt from the stored step for a repeated key.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.role_play.scoring_rubric import SCORE_MEANING
from app.schemas.jsonb.citation import Citation
from app.schemas.jsonb.content import PowerItem

#: REQ-RP-009, on every Role Play response.
SIMULATION_NOTICE = (
    "Educational simulation. It shows how the constitutional framework applies in an "
    "imagined situation; it is not legal advice."
)

OutcomeStatus = Literal["permitted", "prohibited", "conditional"]
SessionStatus = Literal["active", "completed", "abandoned"]
Verdict = Literal["allowed", "not_allowed", "conditions_required", "cannot_determine"]
ClauseResult = Literal["allowed", "not_allowed", "conditions_required", "unresolved"]
NextAction = Literal["answer_questions", "choose_an_option", "revise_or_choose"]


class ClauseAssessment(BaseModel):
    """One evaluated rule (clause) for an action the decision touches (ADR 0018)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    clause: str
    action: str
    result: ClauseResult
    why: str
    conditions: list[str]
    compliant_alternative: str | None
    questions: list[str]
    citations: list[Citation]


class SituationFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    value: str | int | bool
    statement: str


class WrittenAssessment(BaseModel):
    """A written decision's assessment, as shown and as stored with its step (ADR 0018)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict
    label: str
    reason: Literal["missing_facts", "outside_coverage"] | None
    summary: str
    clauses: list[ClauseAssessment]
    outside_coverage: list[str]
    situation_facts: list[SituationFact]
    conflicts: list[str]
    assumptions_not_used: list[str]
    questions: list[str]
    model_explanation: str | None
    learned: list[str]
    score_delta: int
    next_action: NextAction
    next_action_text: str
    notice: str


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RoleItem(_Response):
    id: uuid.UUID
    name: str
    description: str | None
    constitutional_basis: str | None
    powers: list[PowerItem]
    limitations: list[PowerItem]


class ScenarioItem(_Response):
    id: uuid.UUID
    role_id: uuid.UUID
    role_name: str
    title: str | None
    description: str | None
    version: str


class OptionItem(_Response):
    id: uuid.UUID
    title: str | None
    action: str | None


class NodeView(_Response):
    id: uuid.UUID
    situation: str | None
    is_terminal: bool
    options: list[OptionItem]


class StepView(_Response):
    """One decision taken, as it was shown when taken (migration 0009 snapshots)."""

    id: uuid.UUID
    option_id: uuid.UUID | None
    option_title: str | None
    status: OutcomeStatus | None
    explanation: str | None
    consequence: str | None
    citations: list[Citation]
    score_delta: int | None
    created_at: datetime
    # ADR 0018 (optional): a written decision's step. For it ``status`` is null, so the
    # meaning of ``OutcomeStatus`` is unchanged.
    kind: Literal["option", "written"] = "option"
    verdict: Verdict | None = None
    assessment: WrittenAssessment | None = None
    learned: list[str] | None = None


class SessionView(_Response):
    id: uuid.UUID
    scenario: ScenarioItem
    status: SessionStatus
    session_score: int
    started_at: datetime | None
    completed_at: datetime | None
    current_node: NodeView | None
    steps: list[StepView]
    notice: str = SIMULATION_NOTICE
    score_meaning: str = SCORE_MEANING
    # ADR 0018 (optional): written decisions are offered; and, once completed, a summary.
    custom_decisions: bool = False
    summary: SessionSummary | None = None


class SessionSummary(_Response):
    """Computed from the steps, never stored (ADR 0018)."""

    options_by_status: dict[str, int]
    written_by_verdict: dict[str, int]
    educational_points: int
    learned: list[str]


class SessionStart(BaseModel):
    """``POST /role-play/sessions``: resume the active session for the scenario, or start one."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: uuid.UUID


class DecisionRequest(BaseModel):
    """``POST /role-play/sessions/{id}/decisions``. No status, score or XP is accepted."""

    model_config = ConfigDict(extra="forbid")

    option_id: uuid.UUID


class CustomDecisionRequest(BaseModel):
    """``POST /role-play/sessions/{id}/custom-decisions`` (ADR 0018). Text only."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=1000)


class CustomDecisionResult(_Response):
    assessment: WrittenAssessment | None
    emergency: str | None = None
    step: StepView | None
    session: SessionView
    xp_awarded: int = 0


class DecisionResult(_Response):
    step: StepView
    session: SessionView
    xp_awarded: int
    xp_total: int
