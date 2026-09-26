"""Quiz JSONB — §11: ``QuestionOptions`` and ``CorrectAnswer``.

``answer.given_answer`` has no §11 model and deliberately none is defined here:
the specification does not say that a given answer has the shape of a correct
answer, so reusing ``CorrectAnswer`` would invent a contract (ADR 0010, C3).
"""

from __future__ import annotations

from pydantic import ConfigDict, RootModel

from app.schemas.jsonb.base import JsonbModel


class QuestionOption(JsonbModel):
    id: str
    text: str


class QuestionOptions(JsonbModel):
    """``question.options``."""

    options: list[QuestionOption]


class OptionIdsAnswer(JsonbModel):
    option_ids: list[str]


class AnswerPair(JsonbModel):
    left: str
    right: str


class PairsAnswer(JsonbModel):
    pairs: list[AnswerPair]


class BooleanAnswer(JsonbModel):
    boolean: bool


class CorrectAnswer(RootModel[OptionIdsAnswer | PairsAnswer | BooleanAnswer]):
    """``question.correct_answer`` — exactly one of the three §11 shapes.

    Each shape forbids unknown keys, so a value matches at most one of them.
    """

    model_config = ConfigDict(strict=True, frozen=True)
