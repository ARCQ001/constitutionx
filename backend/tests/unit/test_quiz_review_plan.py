"""Planning quiz reviews and publication from a snapshot — REQ-QZ-004, REQ-CNT-009,
REQ-REV-002–005; ADR 0014; without a database."""

from __future__ import annotations

import dataclasses
import uuid

from app.db.models.enums import ContentType
from scripts.quiz.ledger import QuestionDecision
from scripts.quiz.review import Reviewer, ReviewSnapshot, TaggedReview, plan_quiz_reviews
from tests.unit.quiz_builders import (
    CANDIDATES,
    NOW,
    REVIEWER,
    loaded,
    publish_quiz_1,
    question,
    quiz_of,
    snapshot,
    stored_question,
    stored_quiz,
)

REVIEWER_ID = uuid.UUID(int=7)
ACTIVE = {REVIEWER: Reviewer(REVIEWER_ID, True)}
QUIZ_1 = quiz_of("demo-quiz-1")


def review(load=None, reviewers=ACTIVE, tagged=()) -> ReviewSnapshot:  # type: ignore[no-untyped-def]
    return ReviewSnapshot(load=load or snapshot(loaded()), reviewers=reviewers, tagged=tagged)


def test_a_valid_ledger_plans_two_verifications_and_one_publication() -> None:
    plan = plan_quiz_reviews(review(), CANDIDATES, publish_quiz_1(), NOW)
    assert plan.problems == []
    assert [d.entry.subject for d in plan.pending] == [
        "question demo-quiz-1-q1",
        "question demo-quiz-1-q2",
        "quiz demo-quiz-1",
    ]
    assert "quizzes to publish: 1" in plan.report()


def test_an_unverified_article_refuses_every_decision() -> None:
    plan = plan_quiz_reviews(
        review(snapshot(loaded(), verified=False)), CANDIDATES, publish_quiz_1(), NOW
    )
    assert any("Article 14 is not verified" in p for p in plan.problems)
    assert plan.decisions == []


def test_a_missing_or_inactive_reviewer_refuses_every_decision() -> None:
    for reviewers in ({}, {REVIEWER: Reviewer(REVIEWER_ID, False)}):
        plan = plan_quiz_reviews(review(reviewers=reviewers), CANDIDATES, publish_quiz_1(), NOW)
        assert any("does not exist or is not active" in p for p in plan.problems)
        assert plan.decisions == []


def test_candidates_not_loaded_refuse_every_decision() -> None:
    plan = plan_quiz_reviews(review(snapshot()), CANDIDATES, publish_quiz_1(), NOW)
    assert any("is not loaded" in p for p in plan.problems)
    assert plan.decisions == []


def _applied_rows(entries: list, ids: dict[str, uuid.UUID]) -> tuple[TaggedReview, ...]:  # type: ignore[type-arg]
    rows: list[TaggedReview] = []
    for entry in entries:
        kind = ContentType.QUESTION if isinstance(entry, QuestionDecision) else ContentType.QUIZ
        for action in ("submitted", entry.decision):
            rows.append(
                TaggedReview(
                    kind.value,
                    ids[entry.subject],
                    entry.entry_id,
                    action,
                    REVIEWER_ID,
                    entry.reviewed,
                )
            )
    return tuple(rows)


def _published_snapshot() -> tuple[ReviewSnapshot, list]:  # type: ignore[type-arg]
    entries = publish_quiz_1()
    q1, q2 = QUIZ_1.questions
    stored = (
        stored_question(
            q1, status="verified", reviewer_id=REVIEWER_ID, reviewed_at=entries[0].reviewed
        ),
        stored_question(
            q2, status="verified", reviewer_id=REVIEWER_ID, reviewed_at=entries[1].reviewed
        ),
    )
    quizzes = loaded()
    quizzes[QUIZ_1.title] = (stored_quiz("demo-quiz-1", status="published", questions=stored),)
    ids = {
        "question demo-quiz-1-q1": stored[0].id,
        "question demo-quiz-1-q2": stored[1].id,
        "quiz demo-quiz-1": quizzes[QUIZ_1.title][0].id,
    }
    return review(snapshot(quizzes), tagged=_applied_rows(entries, ids)), entries


def test_an_applied_ledger_is_recognised_and_writes_nothing() -> None:
    snap, entries = _published_snapshot()
    plan = plan_quiz_reviews(snap, CANDIDATES, entries, NOW)
    assert plan.problems == [] and plan.pending == [] and len(plan.decisions) == 3


def test_a_stray_tag_or_an_unexplained_state_is_a_problem() -> None:
    snap, entries = _published_snapshot()
    stray = TaggedReview(
        ContentType.QUESTION.value,
        snap.tagged[0].content_id,
        "f" * 16,
        "approved",
        REVIEWER_ID,
        NOW,
    )
    plan = plan_quiz_reviews(
        dataclasses.replace(snap, tagged=(*snap.tagged, stray)), CANDIDATES, entries, NOW
    )
    assert any("tags the ledger does not hold" in p for p in plan.problems)
    untagged = plan_quiz_reviews(
        dataclasses.replace(snap, tagged=()), CANDIDATES, [question("demo-quiz-2-q1")], NOW
    )
    assert any(
        "stored state is not what its applied decisions leave" in p for p in untagged.problems
    )


def test_publication_with_a_question_left_unverified_publishes_nothing() -> None:
    entries = [question("demo-quiz-1-q1"), question("demo-quiz-1-q2", decision="rejected")]
    plan = plan_quiz_reviews(review(), CANDIDATES, entries, NOW)
    assert plan.problems == [] and all(d.entry.subject.startswith("question") for d in plan.pending)
