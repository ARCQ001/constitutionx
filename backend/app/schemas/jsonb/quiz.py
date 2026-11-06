"""Quiz JSONB — §11: ``QuestionOptions``, ``CorrectAnswer`` and ``GivenAnswer``.

``GivenAnswer`` is the contract spec v3.4 gives ``answer.given_answer`` (ADR 0014,
resolving ADR 0010 C3 for the supported types): ``{"option_ids": [...]}`` for an option
question, ``{"boolean": b}`` for ``true_false``. It is a model of its own, not
``CorrectAnswer``: a given answer never has the ``pairs`` shape, because no matching
type is gradable yet. Stored option ids are canonical: unique and sorted.
"""

from __future__ import annotations

from typing import Self

from pydantic import ConfigDict, RootModel, model_validator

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


class GivenOptionIds(JsonbModel):
    """Options chosen for an option question: at least one, unique, sorted."""

    option_ids: list[str]

    @model_validator(mode="after")
    def _canonical(self) -> Self:
        if not self.option_ids or self.option_ids != sorted(set(self.option_ids)):
            raise ValueError("option_ids must be non-empty, unique and sorted")
        return self


class GivenAnswer(RootModel[GivenOptionIds | BooleanAnswer]):
    """``answer.given_answer`` — the choice a user submitted (spec v3.4, §11)."""

    model_config = ConfigDict(strict=True, frozen=True)


class CorrectAnswer(RootModel[OptionIdsAnswer | PairsAnswer | BooleanAnswer]):
    """``question.correct_answer`` — exactly one of the three §11 shapes.

    Each shape forbids unknown keys, so a value matches at most one of them.
    """

    model_config = ConfigDict(strict=True, frozen=True)
