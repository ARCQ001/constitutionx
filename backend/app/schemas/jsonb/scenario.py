"""Scenario Engine JSONB — §11, §17, §18.2, §18.3.

``RuleCondition``, ``RequiredFacts``, ``FactSet`` and ``ScenarioResult``. These
belong to the Scenario Engine alone; Role Play has its own models
(REQ-MOD-003). A model only fixes the *shape*: the rules about what the
Scenario Engine may put in it (REQ-SCN-004…009) are enforced where it writes.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from app.schemas.jsonb.base import JsonbModel
from app.schemas.jsonb.citation import Citation


class Predicate(JsonbModel):
    fact: str
    op: Literal["eq", "in", "gte", "lte", "exists"]
    value: JsonValue


class RuleCondition(JsonbModel):
    """``scenario_rule.condition`` — ``{"all": [Predicate], "any": [Predicate]}``."""

    all: list[Predicate]
    any: list[Predicate]


class RequiredFact(JsonbModel):
    key: str
    question: str


class RequiredFacts(JsonbModel):
    """``scenario_rule.required_facts``."""

    facts: list[RequiredFact]


class Fact(JsonbModel):
    """§18.3 — a fact and its mandatory state label."""

    key: str
    value: JsonValue
    state: Literal["provided", "inferred", "ambiguous", "unknown"]
    evidence_span: str | None


class FactSet(JsonbModel):
    """``scenario_session.extracted_facts``."""

    facts: list[Fact]


class IdentifiedIssue(JsonbModel):
    issue: str
    concept_id: UUID | None


class ApplicableProvision(JsonbModel):
    article: str
    why: str
    citations: list[Citation]


class ScenarioOption(JsonbModel):
    """One action's result. The last three keys are an additive, optional extension (owner
    approved 19 Oct 2026; no migration): they may be absent, so every result stored before
    them still validates, and they never change what ``status`` means.

    * ``rule_status`` — the deciding rule's own status; with ``status == "conditional"`` it
      says what the action would be once the listed facts are confirmed.
    * ``undetermined_reason`` — only with ``status == "unknown"``: ``missing_facts`` (the
      ``questions`` would decide it) or ``outside_rule_set`` (provided facts take the case
      outside the reviewed rules; other provisions have not been evaluated).
    * ``questions`` — the clarifying questions for this action alone.
    """

    title: str
    description: str
    status: Literal["permitted", "prohibited", "conditional", "unknown"]
    preconditions: list[str]
    rule_id: str | None
    citations: list[Citation]
    rule_status: Literal["permitted", "prohibited", "conditional"] | None = None
    undetermined_reason: Literal["missing_facts", "outside_rule_set"] | None = None
    questions: list[str] = []


class ScenarioResult(JsonbModel):
    """``scenario_session.result`` — the §18.2 output schema."""

    situation_summary: str
    facts: list[Fact]
    identified_issues: list[IdentifiedIssue]
    applicable_provisions: list[ApplicableProvision]
    options: list[ScenarioOption]
    clarifying_questions: list[str]
    fact_dependencies: list[str]
    uncertainty_notes: list[str]
    disclaimer: str
