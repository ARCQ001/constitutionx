"""Quiz request and response models — §10.7, §22, REQ-QZ-001, REQ-QZ-003, REQ-QZ-005.

**Before submission** (list and detail) nothing reveals an answer: a question carries
its id, type, prompt, options (``{id, text}`` only, for option questions; null for
``true_false``) and difficulty. ``correct_answer`` and ``explanation`` are not fields of
these models, so no code path can serialize them (REQ-QZ-001).

**Submission** sends the ``version`` the quiz detail returned and one choice per
question: ``{"question_id", "option_ids": [...]}`` for an option question, or
``{"question_id", "boolean": b}`` for ``true_false``. No score, correctness flag or XP
is accepted (REQ-QZ-003). Order does not matter: the canonical form (answers by question
id, option ids sorted) is what is fingerprinted and stored as ``answer.given_answer``
(``GivenAnswer``, spec v3.4).

**The result** is returned once graded, and again, unchanged, for a repeated key: the
score (a percentage, two places), the counts, the XP the attempt earned, and per
question the submitted choice, whether it was right, and the correct answer and
explanation it was graded against — all from the attempt's own stored snapshot, never
from the question as it is now. An attempt written before that snapshot existed
(migration 0008) has ``history_available: false``: its choices, keys and explanations
are ``null``, and only its stored score, counts and XP are returned.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    StringConstraints,
    field_serializer,
    model_validator,
)

from app.db.models.enums import QuestionType
from app.schemas.jsonb.quiz import BooleanAnswer, GivenOptionIds, OptionIdsAnswer, QuestionOption
from app.schemas.provenance import SourceProvenance, utc_whole_seconds

#: A submission answers at most this many questions; a served quiz has no more.
MAX_ANSWERS = 200
MAX_OPTION_IDS = 50

OptionId = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=64)]
Version = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QuizListItem(_Response):
    """``GET /quizzes`` item."""

    id: uuid.UUID
    title: str | None
    topic: str | None
    difficulty: str | None
    question_count: int


class QuizQuestion(_Response):
    """A question as served before submission: no answer key, no explanation."""

    id: uuid.UUID
    question_type: QuestionType
    prompt: str | None
    options: list[QuestionOption] | None
    difficulty: str | None


class QuizDetail(_Response):
    """``GET /quizzes/{id}``: the quiz, its source if it names one, its served questions,
    and the ``version`` a submission must send back."""

    id: uuid.UUID
    title: str | None
    topic: str | None
    difficulty: str | None
    version: str
    source: SourceProvenance | None
    questions: list[QuizQuestion]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class ChoiceIn(_Request):
    """One question's choice: ``option_ids`` or ``boolean``, exactly one of them."""

    question_id: uuid.UUID
    option_ids: Annotated[list[OptionId], Field(min_length=1, max_length=MAX_OPTION_IDS)] | None = (
        None
    )
    boolean: StrictBool | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.option_ids is None) == (self.boolean is None):
            raise ValueError("give option_ids or boolean, not both or neither")
        if self.option_ids is not None and len(set(self.option_ids)) != len(self.option_ids):
            raise ValueError("option_ids must not repeat")
        return self


class QuizSubmission(_Request):
    """``POST /quizzes/{id}/attempts``."""

    version: Version
    answers: Annotated[list[ChoiceIn], Field(min_length=1, max_length=MAX_ANSWERS)]

    def canonical(self, quiz_id: uuid.UUID) -> dict[str, JsonValue]:
        """The payload as fingerprinted: the target quiz, the version, and the answers
        ordered by question id with option ids sorted (order carries no meaning)."""
        answers: list[JsonValue] = [
            {"question_id": str(c.question_id), "option_ids": list[JsonValue](sorted(c.option_ids))}
            if c.option_ids is not None
            else {"question_id": str(c.question_id), "boolean": c.boolean}
            for c in sorted(self.answers, key=lambda c: str(c.question_id))
        ]
        return {"quiz_id": str(quiz_id), "version": self.version, "answers": answers}


class AnswerResult(_Response):
    question_id: uuid.UUID
    given_answer: GivenOptionIds | BooleanAnswer | None
    is_correct: bool
    correct_answer: OptionIdsAnswer | BooleanAnswer | None
    explanation: str | None


class QuizAttemptResult(_Response):
    """A graded attempt."""

    id: uuid.UUID
    quiz_id: uuid.UUID
    score: Decimal
    total: int
    correct: int
    submitted_at: AwareDatetime
    xp_awarded: int
    history_available: bool
    answers: list[AnswerResult]

    @field_serializer("score")
    def _score(self, value: Decimal) -> float:
        return float(value)

    @field_serializer("submitted_at")
    def _submitted_at(self, value: datetime) -> str:
        return utc_whole_seconds(value)
