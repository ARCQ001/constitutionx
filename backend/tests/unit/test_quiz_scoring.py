"""Quiz grading — REQ-QZ-003: deterministic, server-side, from choices only."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.db.models.enums import QuestionType
from app.domain.quiz import scoring
from app.domain.quiz.scoring import Choice, KeyedQuestion

MCQ = KeyedQuestion(
    id=uuid.UUID(int=1),
    question_type=QuestionType.MCQ,
    option_ids=frozenset({"a", "b", "c"}),
    correct_options=frozenset({"b"}),
    correct_boolean=None,
)
MULTI = KeyedQuestion(
    id=uuid.UUID(int=2),
    question_type=QuestionType.SCENARIO,
    option_ids=frozenset({"x", "y", "z"}),
    correct_options=frozenset({"x", "z"}),
    correct_boolean=None,
)
TRUE_FALSE = KeyedQuestion(
    id=uuid.UUID(int=3),
    question_type=QuestionType.TRUE_FALSE,
    option_ids=None,
    correct_options=None,
    correct_boolean=False,
)
QUIZ = [MCQ, MULTI, TRUE_FALSE]


def _all_right() -> list[Choice]:
    return [
        Choice(MCQ.id, option_ids=("b",)),
        Choice(MULTI.id, option_ids=("z", "x")),
        Choice(TRUE_FALSE.id, boolean=False),
    ]


def test_a_fully_right_submission_scores_100() -> None:
    result = scoring.grade(QUIZ, _all_right())

    assert (result.correct, result.total, result.score) == (3, 3, Decimal("100.00"))
    assert [g.question_id for g in result.graded] == [q.id for q in QUIZ]  # question order


def test_an_option_choice_is_right_only_as_the_exact_set() -> None:
    partial = [
        Choice(MCQ.id, option_ids=("a",)),
        Choice(MULTI.id, option_ids=("x",)),  # part of the set is wrong
        Choice(TRUE_FALSE.id, boolean=True),
    ]

    result = scoring.grade(QUIZ, partial)

    assert [g.is_correct for g in result.graded] == [False, False, False]
    assert result.score == Decimal("0.00")


def test_answers_may_come_in_any_order() -> None:
    assert scoring.grade(QUIZ, list(reversed(_all_right()))).correct == 3


@pytest.mark.parametrize(
    ("correct", "total", "expected"),
    [(2, 3, "66.67"), (1, 3, "33.33"), (1, 8, "12.50"), (1, 200, "0.50"), (0, 1, "0.00")],
)
def test_the_score_is_a_two_place_percentage_rounded_half_up(
    correct: int, total: int, expected: str
) -> None:
    assert scoring.score(correct, total) == Decimal(expected)


@pytest.mark.parametrize(("correct", "total"), [(1, 0), (-1, 3), (4, 3)])
def test_an_impossible_score_is_refused(correct: int, total: int) -> None:
    with pytest.raises(ValueError):
        scoring.score(correct, total)


def _issues(choices: list[Choice]) -> list[tuple[str, str]]:
    return [(p.field, p.issue) for p in scoring.problems(QUIZ, choices)]


def test_a_valid_submission_has_no_problems() -> None:
    assert _issues(_all_right()) == []


def test_an_unknown_question_is_named_by_its_index() -> None:
    choices = [*_all_right(), Choice(uuid.UUID(int=99), boolean=True)]

    assert _issues(choices) == [("answers.3.question_id", "is not in this quiz")]


def test_a_question_answered_twice_is_refused() -> None:
    choices = [*_all_right(), Choice(MCQ.id, option_ids=("a",))]

    assert ("answers.0.question_id", "is answered more than once") in _issues(choices)
    assert ("answers.3.question_id", "is answered more than once") in _issues(choices)


def test_an_unanswered_question_is_refused() -> None:
    assert _issues(_all_right()[:2]) == [("answers", "must answer every question")]


def test_an_option_the_question_lacks_is_refused() -> None:
    choices = _all_right()
    choices[0] = Choice(MCQ.id, option_ids=("b", "nope"))

    assert _issues(choices) == [("answers.0.option_ids", "names an option this question lacks")]


def test_the_wrong_kind_of_choice_is_refused() -> None:
    choices = _all_right()
    choices[0] = Choice(MCQ.id, boolean=True)
    choices[2] = Choice(TRUE_FALSE.id, option_ids=("a",))

    assert _issues(choices) == [
        ("answers.0.option_ids", "is required for this question"),
        ("answers.2.boolean", "is required for this question"),
    ]


def test_grading_an_invalid_submission_is_refused() -> None:
    with pytest.raises(ValueError):
        scoring.grade(QUIZ, _all_right()[:1])


@pytest.mark.parametrize(
    "question",
    [
        KeyedQuestion(uuid.UUID(int=5), QuestionType.MCQ, frozenset({"a"}), frozenset(), None),
        KeyedQuestion(uuid.UUID(int=5), QuestionType.MCQ, frozenset({"a"}), frozenset({"b"}), None),
        KeyedQuestion(uuid.UUID(int=5), QuestionType.MCQ, None, frozenset({"a"}), None),
        KeyedQuestion(uuid.UUID(int=5), QuestionType.TRUE_FALSE, None, None, None),
        KeyedQuestion(uuid.UUID(int=5), QuestionType.ARTICLE_MATCH, None, None, None),
    ],
)
def test_a_malformed_or_ungradable_key_is_not_well_formed(question: KeyedQuestion) -> None:
    assert not scoring.is_well_formed(question)


def test_the_served_types_are_exactly_the_gradable_ones() -> None:
    assert {
        QuestionType.MCQ,
        QuestionType.SCENARIO,
        QuestionType.TRUE_FALSE,
    } == scoring.GRADABLE_TYPES
    for question in QUIZ:
        assert scoring.is_well_formed(question)


def test_the_version_changes_with_the_quiz_or_any_question() -> None:
    quiz_id, at = uuid.UUID(int=10), datetime(2026, 10, 12, tzinfo=UTC)
    questions = [(uuid.UUID(int=1), at), (uuid.UUID(int=2), at)]
    base = scoring.version(quiz_id, at, questions)

    assert scoring.version(quiz_id, at, list(reversed(questions))) == base  # order-free
    assert scoring.version(quiz_id, at + timedelta(seconds=1), questions) != base
    assert (
        scoring.version(quiz_id, at, [questions[0], (uuid.UUID(int=2), at + timedelta(1))]) != base
    )
    assert scoring.version(quiz_id, at, questions[:1]) != base
    assert len(base) == 64
