"""Scenario Engine request and response models — §9.7 (``/scenarios``), §18.2, REQ-SCN-008/009.

Every result carries the disclaimer (REQ-SCN-008) and statuses set only by the Rule Engine
(REQ-SCN-007). An emergency answer is the help message alone (REQ-SCN-009).
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.jsonb.scenario import ScenarioResult


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ScenarioItem(_Response):
    id: uuid.UUID
    title: str | None
    description: str | None
    category: str | None
    difficulty: Literal["beginner", "intermediate", "advanced"] | None


class ScenarioDetail(ScenarioItem):
    initial_context: str | None
    #: The facts the scenario's rules depend on, as questions (REQ-SCN-006).
    fact_questions: list[str]


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: uuid.UUID
    situation: str = Field(min_length=10, max_length=2000)


class AnalyzeResponse(_Response):
    session_id: uuid.UUID | None
    emergency: str | None
    result: ScenarioResult | None
    notice: str = (
        "AI-assisted, source-grounded explanation. Permitted/prohibited statuses come from "
        "fixed rules, not the AI. Not legal advice."
    )
