"""Planning a quiz draft load from a snapshot — ADR 0014; without a database."""

from __future__ import annotations

import dataclasses

from scripts.quiz.load import StoredArticle, plan_quiz_load
from tests.unit.quiz_builders import (
    ARTICLE_IDS,
    CANDIDATES,
    loaded,
    quiz_of,
    snapshot,
    stored_question,
    stored_quiz,
)

QUIZ_1 = quiz_of("demo-quiz-1")


def test_an_empty_database_inserts_every_quiz_and_question_as_drafts() -> None:
    plan = plan_quiz_load(snapshot(), CANDIDATES)
    assert plan.ok
    assert plan.new_quizzes == [f"demo-quiz-{n}" for n in range(1, 6)]
    assert plan.question_inserts == 10


def test_loading_again_inserts_nothing() -> None:
    plan = plan_quiz_load(snapshot(loaded()), CANDIDATES)
    assert plan.ok and plan.question_inserts == 0 and len(plan.unchanged) == 10


def test_a_draft_quiz_lacking_a_question_gains_only_that_question() -> None:
    quizzes = loaded()
    quizzes[QUIZ_1.title] = (
        stored_quiz("demo-quiz-1", questions=(stored_question(QUIZ_1.questions[0]),)),
    )
    plan = plan_quiz_load(snapshot(quizzes), CANDIDATES)
    assert plan.ok and plan.inserts == {"demo-quiz-1": ["demo-quiz-1-q2"]}
    assert plan.new_quizzes == []


def test_a_published_quiz_never_gains_a_question() -> None:
    quizzes = loaded()
    quizzes[QUIZ_1.title] = (
        stored_quiz(
            "demo-quiz-1",
            status="published",
            questions=(stored_question(QUIZ_1.questions[0], status="verified"),),
        ),
    )
    plan = plan_quiz_load(snapshot(quizzes), CANDIDATES)
    assert not plan.ok and any("cannot gain questions" in c for c in plan.conflicts)
    assert plan.question_inserts == 0


def test_any_conflict_inserts_nothing_anywhere() -> None:
    quizzes = loaded()
    changed = stored_question(QUIZ_1.questions[0], explanation="Something else.")
    quizzes[QUIZ_1.title] = (
        stored_quiz("demo-quiz-1", questions=(changed, stored_question(QUIZ_1.questions[1]))),
    )
    del quizzes[CANDIDATES.quizzes()[4].title]  # quiz 5 would otherwise be inserted
    plan = plan_quiz_load(snapshot(quizzes), CANDIDATES)
    assert any("differs from the candidate" in c for c in plan.conflicts)
    assert plan.new_quizzes == [] and plan.question_inserts == 0


def test_an_extra_stored_question_or_a_repeated_title_is_a_conflict() -> None:
    quizzes = loaded()
    extra = stored_question(QUIZ_1.questions[0], id=ARTICLE_IDS["12"], prompt="Another?")
    base = stored_quiz("demo-quiz-1")
    quizzes[QUIZ_1.title] = (dataclasses.replace(base, questions=(*base.questions, extra)),)
    assert any(
        "not candidates of this quiz" in c
        for c in plan_quiz_load(snapshot(quizzes), CANDIDATES).conflicts
    )
    twice = loaded()
    twice[QUIZ_1.title] = (stored_quiz("demo-quiz-1"), stored_quiz("demo-quiz-1"))
    assert any(
        "share its title" in c for c in plan_quiz_load(snapshot(twice), CANDIDATES).conflicts
    )


def test_the_source_and_every_referenced_article_must_be_loaded_as_committed() -> None:
    assert not plan_quiz_load(snapshot(source=False), CANDIDATES).ok
    snap = snapshot()
    articles = dict(snap.articles)
    articles["21A"] = StoredArticle(ARTICLE_IDS["21A"], False, True, False)
    plan = plan_quiz_load(dataclasses.replace(snap, articles=articles), CANDIDATES)
    assert any("Article 21A is not loaded as committed" in c for c in plan.conflicts)
    assert plan.question_inserts == 0
