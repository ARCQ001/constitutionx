"""Quiz grading — REQ-QZ-003 (deterministic and server-side), REQ-QZ-005.

Pure functions over plain values: no database, no HTTP. The client never sends a score
or a correctness flag; it sends choices, and everything else is computed here.

**Gradable types.** A question type is gradable when its §11 ``CorrectAnswer`` shape
says unambiguously what a choice is:

- ``mcq`` and ``scenario``: ``{"option_ids": [...]}`` over the question's own options.
  A choice is correct when it names exactly the correct set (order and repetition do
  not matter; a partly right set is wrong);
- ``true_false``: ``{"boolean": b}``. A choice is correct when it is ``b``.

The ``*_match`` types store ``{"pairs": ...}``, but §11 says nothing of which options
are left and which right, so they cannot be presented or graded without inventing that
rule; the ``visual``, ``video`` and ``role_play`` types depend on modules not built.
None of these is gradable yet, and a quiz containing one is not served.

**Score** is the percentage of correct answers, rounded half up to two places, which
is what ``NUMERIC(5,2)`` holds: 0.00 to 100.00.

**Version.** A digest of the quiz's identity and its served questions' identities and
update times. The client sends back the version it was shown; any change to the quiz
or its served questions in between makes the submission stale, so an answer is never
graded against a question the user did not see.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.db.models.enums import QuestionType

OPTION_TYPES = frozenset({QuestionType.MCQ, QuestionType.SCENARIO})
BOOLEAN_TYPES = frozenset({QuestionType.TRUE_FALSE})
GRADABLE_TYPES = OPTION_TYPES | BOOLEAN_TYPES

_HUNDRED = Decimal(100)
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class KeyedQuestion:
    """A served question with what grading needs: its options and its correct answer.

    ``option_ids`` is None for a boolean question; ``correct_options`` is set for an
    option question and ``correct_boolean`` for a boolean one.
    """

    id: uuid.UUID
    question_type: QuestionType
    option_ids: frozenset[str] | None
    correct_options: frozenset[str] | None
    correct_boolean: bool | None


@dataclass(frozen=True, slots=True)
class Choice:
    """What a user chose for one question: option ids, or a boolean — never both."""

    question_id: uuid.UUID
    option_ids: tuple[str, ...] | None = None
    boolean: bool | None = None


@dataclass(frozen=True, slots=True)
class Problem:
    """Why a submission cannot be graded: ``answers.<index>.<field>`` and the rule."""

    field: str
    issue: str


@dataclass(frozen=True, slots=True)
class Graded:
    question_id: uuid.UUID
    is_correct: bool


@dataclass(frozen=True, slots=True)
class Result:
    graded: tuple[Graded, ...]

    @property
    def total(self) -> int:
        return len(self.graded)

    @property
    def correct(self) -> int:
        return sum(1 for g in self.graded if g.is_correct)

    @property
    def score(self) -> Decimal:
        return score(self.correct, self.total)


def is_well_formed(question: KeyedQuestion) -> bool:
    """The stored key fits the type: a non-empty correct set within the options, or a
    boolean. A served question that is not well formed is an integrity fault."""
    if question.question_type in OPTION_TYPES:
        options, correct = question.option_ids, question.correct_options
        return (
            bool(options)
            and bool(correct)
            and correct is not None
            and correct <= (options or frozenset())
        )
    if question.question_type in BOOLEAN_TYPES:
        return question.correct_boolean is not None
    return False


def score(correct: int, total: int) -> Decimal:
    """Percentage of ``total`` answered correctly, two places, rounded half up."""
    if total <= 0 or not 0 <= correct <= total:
        raise ValueError("a score needs 0 <= correct <= total and total > 0")
    return (Decimal(correct) * _HUNDRED / Decimal(total)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _choice_problem(index: int, question: KeyedQuestion, choice: Choice) -> Problem | None:
    if question.question_type in BOOLEAN_TYPES:
        if choice.boolean is None:
            return Problem(f"answers.{index}.boolean", "is required for this question")
        return None
    if choice.option_ids is None:
        return Problem(f"answers.{index}.option_ids", "is required for this question")
    if not set(choice.option_ids) <= (question.option_ids or frozenset()):
        return Problem(f"answers.{index}.option_ids", "names an option this question lacks")
    return None


def problems(questions: Sequence[KeyedQuestion], choices: Sequence[Choice]) -> list[Problem]:
    """Every reason the choices are not exactly one valid answer per question."""
    by_id = {q.id: q for q in questions}
    seen = Counter(c.question_id for c in choices)
    found: list[Problem] = []
    for index, choice in enumerate(choices):
        question = by_id.get(choice.question_id)
        if question is None:
            found.append(Problem(f"answers.{index}.question_id", "is not in this quiz"))
        elif seen[choice.question_id] > 1:
            found.append(Problem(f"answers.{index}.question_id", "is answered more than once"))
        else:
            problem = _choice_problem(index, question, choice)
            if problem is not None:
                found.append(problem)
    if any(q.id not in seen for q in questions):
        found.append(Problem("answers", "must answer every question"))
    return found


def _is_correct(question: KeyedQuestion, choice: Choice) -> bool:
    if question.question_type in BOOLEAN_TYPES:
        return choice.boolean is question.correct_boolean
    return frozenset(choice.option_ids or ()) == question.correct_options


def grade(questions: Sequence[KeyedQuestion], choices: Sequence[Choice]) -> Result:
    """Grade choices that ``problems`` found nothing wrong with, in question order."""
    if problems(questions, choices):
        raise ValueError("grade only a valid submission")
    by_question = {c.question_id: c for c in choices}
    return Result(tuple(Graded(q.id, _is_correct(q, by_question[q.id])) for q in questions))


def version(
    quiz_id: uuid.UUID, quiz_updated_at: datetime, questions: Sequence[tuple[uuid.UUID, datetime]]
) -> str:
    """A digest of the quiz and its served questions as shown: any change alters it."""
    parts = [f"{quiz_id}:{quiz_updated_at.isoformat()}"]
    parts += [f"{qid}:{updated.isoformat()}" for qid, updated in sorted(questions)]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
