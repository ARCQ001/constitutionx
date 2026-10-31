"""§11 JSONB models — REQ-JSN-001, REQ-JSN-002, REQ-JSN-003.

Each model accepts its §11 shape exactly and refuses anything else: unknown
keys, missing keys, wrong types, values outside an enumerated set. All fixture
values are synthetic; none is constitutional content (REQ-AGT-003).
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_core import to_json

from app.schemas.jsonb.citation import Citation, CitationList
from app.schemas.jsonb.content import FunctionList, KeyPoints, LimitationList, PowerList
from app.schemas.jsonb.gamification import AchievementCriteria
from app.schemas.jsonb.media import RenditionList, TranscriptSegments
from app.schemas.jsonb.quiz import CorrectAnswer, QuestionOptions
from app.schemas.jsonb.role_play import RoleplayState
from app.schemas.jsonb.scenario import FactSet, RequiredFacts, RuleCondition, ScenarioResult
from app.schemas.jsonb.visual import NodePosition

CITATION: dict[str, Any] = {
    "citation_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "chunk_id": "fixture-chunk",
    "source_id": "0b0f5c1e-2d4a-4b6c-8d9e-0f1a2b3c4d5e",
    "document": "Fixture document",
    "authority": "Fixture authority",
    "version": "1.0",
    "article": None,
    "part": None,
    "clause": None,
    "page": None,
    "media_id": None,
    "start_seconds": None,
    "effective_date": "2026-01-26",
}
ITEM = {
    "title": "t",
    "description": "d",
    "article_refs": ["fixture"],
    "citation_chunk_id": None,
    # ADR 0018 optional profile fields (absent in older rows: see the legacy test).
    "kind": "power",
    "holder": "individual_office",
    "requires": None,
}
FACT = {"key": "k", "value": None, "state": "unknown", "evidence_span": None}

# Every §11 model with one valid value (17 models).
VALID: dict[type[BaseModel], Any] = {
    KeyPoints: {"points": [{"text": "t", "citation_chunk_id": None}]},
    PowerList: {"items": [ITEM]},
    FunctionList: {"items": [ITEM]},
    LimitationList: {"items": [ITEM]},
    AchievementCriteria: {"type": "count", "metric": "m", "threshold": 3, "scope": None},
    NodePosition: {"x": 1.5, "y": -2.0, "layer": None},
    RuleCondition: {"all": [{"fact": "f", "op": "eq", "value": 1}], "any": []},
    RequiredFacts: {"facts": [{"key": "k", "question": "q"}]},
    FactSet: {"facts": [FACT]},
    ScenarioResult: {
        "situation_summary": "s",
        "facts": [FACT],
        "identified_issues": [{"issue": "i", "concept_id": None}],
        "applicable_provisions": [{"article": "fixture", "why": "w", "citations": [CITATION]}],
        "options": [
            {
                "title": "t",
                "description": "d",
                "status": "unknown",
                "preconditions": [],
                "rule_id": None,
                "citations": [],
                "rule_status": None,
                "undetermined_reason": "missing_facts",
                "questions": ["q"],
            }
        ],
        "clarifying_questions": ["q"],
        "fact_dependencies": [],
        "uncertainty_notes": [],
        "disclaimer": "d",
    },
    RoleplayState: {"variables": {"a": "x", "b": 1, "c": True}, "flags": ["f"], "turn": 0},
    Citation: CITATION,
    CitationList: {"citations": [CITATION]},
    QuestionOptions: {"options": [{"id": "a", "text": "t"}]},
    CorrectAnswer: {"option_ids": ["a"]},
    RenditionList: {
        "renditions": [
            {
                "label": "720p",
                "width": 1280,
                "height": 720,
                "bitrate_kbps": 2500,
                "codec": "h264",
                "storage_key": "k",
            }
        ]
    },
    TranscriptSegments: {
        "segments": [
            {"index": 0, "start_seconds": 0.0, "end_seconds": 8.4, "text": "t", "chunk_id": None}
        ]
    },
}
IDS = [model.__name__ for model in VALID]


def _validate(model: type[BaseModel], value: Any) -> BaseModel:
    return model.model_validate_json(to_json(value))


def test_every_section_11_model_is_covered() -> None:
    assert len(VALID) == 17


@pytest.mark.parametrize(("model", "value"), VALID.items(), ids=IDS)
def test_the_section_11_shape_is_accepted_and_round_trips(
    model: type[BaseModel], value: Any
) -> None:
    assert _validate(model, value).model_dump(mode="json") == value


@pytest.mark.parametrize(
    ("model", "value"),
    [(m, v) for m, v in VALID.items() if m is not CorrectAnswer],
    ids=[i for i in IDS if i != "CorrectAnswer"],
)
def test_an_unknown_key_is_rejected(model: type[BaseModel], value: Any) -> None:
    with pytest.raises(ValidationError, match="extra_forbidden|Extra inputs"):
        _validate(model, {**value, "unexpected": 1})


@pytest.mark.parametrize(
    ("model", "value"),
    [(m, v) for m, v in VALID.items() if m is not CorrectAnswer],
    ids=[i for i in IDS if i != "CorrectAnswer"],
)
def test_every_key_is_required(model: type[BaseModel], value: Any) -> None:
    for key in value:
        incomplete = {k: v for k, v in value.items() if k != key}
        with pytest.raises(ValidationError):
            _validate(model, incomplete)


@pytest.mark.parametrize(
    ("model", "path", "wrong"),
    [
        (AchievementCriteria, ["threshold"], "3"),  # string for int: never coerced
        (AchievementCriteria, ["threshold"], 3.0),  # float for int
        (NodePosition, ["layer"], True),  # bool for int
        (RoleplayState, ["turn"], "1"),
        (TranscriptSegments, ["segments", 0, "index"], 0.5),
        (RenditionList, ["renditions", 0, "width"], "1280"),
        (Citation, ["page"], "12"),
        (Citation, ["chunk_id"], 7),  # int for str
        (KeyPoints, ["points", 0, "text"], None),  # null where §11 does not allow it
    ],
)
def test_a_wrong_type_raises_and_is_not_coerced(
    model: type[BaseModel], path: list[str | int], wrong: object
) -> None:
    """REQ-JSN-002: a write that fails validation raises; nothing is coerced."""
    value = copy.deepcopy(VALID[model])
    target: Any = value
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = wrong

    with pytest.raises(ValidationError):
        _validate(model, value)


@pytest.mark.parametrize(
    ("model", "path", "wrong"),
    [
        (AchievementCriteria, ["type"], "total"),
        (RuleCondition, ["all", 0, "op"], "neq"),
        (FactSet, ["facts", 0, "state"], "assumed"),
        (ScenarioResult, ["options", 0, "status"], "allowed"),
        (Citation, ["citation_id"], "not-a-uuid"),
        (Citation, ["effective_date"], "26/01/2026"),
    ],
)
def test_values_outside_the_specified_set_are_rejected(
    model: type[BaseModel], path: list[str | int], wrong: object
) -> None:
    value = copy.deepcopy(VALID[model])
    target: Any = value
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = wrong

    with pytest.raises(ValidationError):
        _validate(model, value)


def test_a_json_integer_is_a_valid_float() -> None:
    """JSON has one number type: ``1`` is accepted where §11 says float."""
    position = NodePosition.model_validate_json(to_json({"x": 1, "y": 2, "layer": 0}))

    assert position.x == 1.0


@pytest.mark.parametrize(
    "value",
    [{"option_ids": ["a", "b"]}, {"pairs": [{"left": "l", "right": "r"}]}, {"boolean": False}],
)
def test_correct_answer_accepts_each_of_its_three_shapes(value: dict[str, Any]) -> None:
    assert _validate(CorrectAnswer, value).model_dump(mode="json") == value


@pytest.mark.parametrize(
    "value",
    [
        {"option_ids": ["a"], "boolean": True},  # two shapes at once
        {"boolean": "true"},  # string for bool
        {"pairs": [{"left": "l"}]},
        {"answer": "a"},
        {},
    ],
)
def test_correct_answer_rejects_anything_else(value: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _validate(CorrectAnswer, value)


def test_roleplay_variables_keep_bool_and_int_apart() -> None:
    state = RoleplayState.model_validate_json(
        to_json({"variables": {"flag": True, "count": 1}, "flags": [], "turn": 1})
    )

    assert state.variables == {"flag": True, "count": 1}
    assert type(state.variables["flag"]) is bool
    assert type(state.variables["count"]) is int


def test_models_are_immutable() -> None:
    position = NodePosition.model_validate_json(to_json(VALID[NodePosition]))

    with pytest.raises(ValidationError):
        position.x = 9.0


def test_a_power_item_stored_before_the_profile_fields_still_validates() -> None:
    """ADR 0018: the three profile fields are optional, so earlier rows stay valid."""
    from app.schemas.jsonb.content import PowerItem

    legacy: dict[str, Any] = {
        "title": "t",
        "description": "d",
        "article_refs": [],
        "citation_chunk_id": None,
    }
    item = PowerItem.model_validate(legacy)
    assert (item.kind, item.holder, item.requires) == (None, None, None)
    with pytest.raises(ValidationError):
        PowerItem.model_validate({**legacy, "holder": "prime_minister"})
