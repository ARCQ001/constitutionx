"""§10.5 — Scenario Engine (4 tables).

The Scenario Engine's tables, enums and JSONB models are its own: nothing here
is shared with Role Play (REQ-MOD-003). Rules and outcomes belong to their
scenario (``CASCADE``); a user's session references a scenario (``RESTRICT``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import VERIFICATION_STATUS, VerificationStatus, pg_enum
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.citation import Citation
from app.schemas.jsonb.scenario import FactSet, RequiredFacts, RuleCondition, ScenarioResult


class ScenarioDifficulty(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class ScenarioRuleStatus(StrEnum):
    PERMITTED = "permitted"
    PROHIBITED = "prohibited"
    CONDITIONAL = "conditional"


SCENARIO_DIFFICULTY = pg_enum(ScenarioDifficulty, "scenario_difficulty")
SCENARIO_RULE_STATUS = pg_enum(ScenarioRuleStatus, "scenario_rule_status")

_SCENARIO_ID = "scenario.id"


class Scenario(Record, Base):
    __tablename__ = "scenario"

    title: Mapped[str | None]
    description: Mapped[str | None]
    category: Mapped[str | None]
    difficulty: Mapped[ScenarioDifficulty | None] = mapped_column(SCENARIO_DIFFICULTY)
    initial_context: Mapped[str | None]
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )
    version: Mapped[str | None]
    # Review (proposed D7, migration 0011): only a verified scenario with verified rules is
    # analysed; a correction is a new version (``supersedes_id``).
    verification_status: Mapped[VerificationStatus] = mapped_column(
        VERIFICATION_STATUS, server_default=text("'draft'::verification_status")
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SCENARIO_ID, ondelete="RESTRICT")
    )


class ScenarioRule(Record, Base):
    __tablename__ = "scenario_rule"

    scenario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SCENARIO_ID, ondelete="CASCADE"))
    condition: Mapped[RuleCondition] = mapped_column(ValidatedJSONB(RuleCondition))
    action: Mapped[str | None]
    status: Mapped[ScenarioRuleStatus | None] = mapped_column(SCENARIO_RULE_STATUS)
    explanation: Mapped[str | None]
    citation: Mapped[Citation] = mapped_column(ValidatedJSONB(Citation))
    required_facts: Mapped[RequiredFacts | None] = mapped_column(ValidatedJSONB(RequiredFacts))
    priority: Mapped[int] = mapped_column(server_default=text("100"))
    version: Mapped[str | None]
    effective_date: Mapped[date | None]
    verification_status: Mapped[VerificationStatus] = mapped_column(
        VERIFICATION_STATUS, server_default=text("'draft'::verification_status")
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]


class ScenarioOutcome(Record, Base):
    __tablename__ = "scenario_outcome"

    scenario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SCENARIO_ID, ondelete="CASCADE"))
    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scenario_rule.id", ondelete="CASCADE"))
    outcome: Mapped[str | None]
    consequence: Mapped[str | None]
    next_step: Mapped[str | None]


class ScenarioSession(Record, Base):
    """A user's analysis. ``input_text`` is the most sensitive column in the app
    (REQ-ACC-011): never logged, never sent to analytics."""

    __tablename__ = "scenario_session"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SCENARIO_ID, ondelete="RESTRICT")
    )
    input_text: Mapped[str | None]
    extracted_facts: Mapped[FactSet | None] = mapped_column(ValidatedJSONB(FactSet))
    result: Mapped[ScenarioResult | None] = mapped_column(ValidatedJSONB(ScenarioResult))
