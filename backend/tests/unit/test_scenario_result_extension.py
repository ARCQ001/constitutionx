"""The optional ScenarioOption extension (rule_status, undetermined_reason, questions):
additive, no migration, and every result stored before it still validates."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from pydantic import ValidationError

from app.ai.retrieval import Match
from app.schemas.jsonb.scenario import ScenarioOption, ScenarioResult
from tests.ai_fakes import FakeStore
from tests.unit.test_scenario_graph import (
    A22,
    ARRESTED,
    EXPLAINED,
    ScriptedProvider,
    deps,
    extraction,
)

LEGACY_OPTION: dict[str, Any] = {
    "title": "Act",
    "description": "x",
    "status": "unknown",
    "preconditions": [],
    "rule_id": None,
    "citations": [],
}
LEGACY_RESULT: dict[str, Any] = {
    "situation_summary": "s",
    "facts": [],
    "identified_issues": [],
    "applicable_provisions": [],
    "options": [LEGACY_OPTION],
    "clarifying_questions": [],
    "fact_dependencies": [],
    "uncertainty_notes": [],
    "disclaimer": "d",
}


def test_a_result_stored_before_the_extension_still_validates() -> None:
    result = ScenarioResult.model_validate(LEGACY_RESULT)
    option = result.options[0]
    assert (option.rule_status, option.undetermined_reason, option.questions) == (None, None, [])


def test_the_extension_round_trips() -> None:
    option = ScenarioOption.model_validate(
        {
            **LEGACY_OPTION,
            "rule_status": None,
            "undetermined_reason": "outside_rule_set",
            "questions": [],
        }
    )
    assert ScenarioOption.model_validate_json(option.model_dump_json()) == option


@pytest.mark.parametrize(
    "change",
    [{"undetermined_reason": "unsure"}, {"rule_status": "unknown"}, {"questions": "q"}],
)
def test_invalid_extension_values_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ScenarioOption.model_validate({**LEGACY_OPTION, **change})


def test_the_graph_fills_the_extension_per_action() -> None:
    from app.ai.graphs.scenario import run

    provider = ScriptedProvider(extraction(ARRESTED), [EXPLAINED])
    state = asyncio.run(
        run(
            deps(provider, FakeStore({"auth": [Match(A22, 0.9)]})),
            "My brother was arrested yesterday.",
            deadline_seconds=10,
        )
    )
    options = {o["title"]: o for o in state.result["options"]}
    held = next(o for t, o in options.items() if t.startswith("Being held"))
    assert held["status"] == "unknown"
    assert held["undetermined_reason"] == "missing_facts"
    assert "How many hours have you been held?" in held["questions"]
    produce = options["Ask to be produced before the nearest magistrate"]
    assert (produce["status"], produce["rule_status"], produce["undetermined_reason"]) == (
        "permitted",
        "permitted",
        None,
    )
    ScenarioResult.model_validate(state.result, strict=False)
