"""Builders for the quiz tool tests: candidate files, ledger decisions and snapshots.

Everything is built from the committed Part III extraction and the prepared candidate
file; reviewer accounts are synthetic (``*@example.test``) and decisions are fixtures,
never the Content Reviewer's.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.part_iii.artifact import read_artifact
from scripts.part_iii.source import EXPECTED_SHA256
from scripts.quiz.candidates import (
    CANDIDATES_PATH,
    Candidate,
    CandidateQuiz,
    CandidateSet,
    fingerprint,
    read_candidates,
)
from scripts.quiz.ledger import QuestionDecision, QuizDecision
from scripts.quiz.load import (
    QuizSnapshot,
    StoredArticle,
    StoredQuestion,
    StoredQuiz,
    expected_question,
)

PART_III = read_artifact()
CANDIDATES = read_candidates(PART_III)
NOW = datetime(2026, 10, 16, 12, 0, 0, tzinfo=UTC)
REVIEWER = "reviewer@example.test"
SOURCE_ID = uuid.UUID(int=1)
ARTICLE_IDS = {number: uuid.UUID(int=100 + i) for i, number in enumerate(PART_III.by_number())}


def quiz_of(key: str) -> CandidateQuiz:
    found = CANDIDATES.quiz(key)
    if found is None:
        raise KeyError(key)
    return found


def raw_records() -> list[dict[str, Any]]:
    lines = CANDIDATES_PATH.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def rehash(record: dict[str, Any]) -> dict[str, Any]:
    body = {key: value for key, value in record.items() if key != "review_sha256"}
    return {**body, "review_sha256": fingerprint(body)}


def write_records(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )
    return path


def candidate_set(path: Path) -> CandidateSet:
    return read_candidates(PART_III, path)


# ------------------------------------------------------------------- decisions

ALL_CHECKED = {
    "one_correct_answer_matches_source": True,
    "accurate_and_not_misleading": True,
    "citation_correct": True,
}


def question(key: str, **overrides: Any) -> QuestionDecision:
    candidate = CANDIDATES.by_key()[key]
    fields: dict[str, Any] = {
        "kind": "question",
        "candidate_key": key,
        "review_sha256": candidate.review_sha256,
        "source_sha256": EXPECTED_SHA256,
        "reviewer_email": REVIEWER,
        "reviewed_at": "2026-10-16T09:00:00Z",
        "decision": "approved",
        "notes": "Synthetic fixture: compared with the cited Article.",
        "checks": dict(ALL_CHECKED),
    }
    return QuestionDecision.model_validate({**fields, **overrides})


def quiz(key: str, **overrides: Any) -> QuizDecision:
    found = CANDIDATES.quiz(key)
    assert found is not None
    fields: dict[str, Any] = {
        "kind": "quiz",
        "quiz_key": key,
        "membership_sha256": found.membership_sha256,
        "reviewer_email": REVIEWER,
        "reviewed_at": "2026-10-16T09:30:00Z",
        "decision": "approved",
        "notes": "Synthetic fixture: every question approved.",
    }
    return QuizDecision.model_validate({**fields, **overrides})


def publish_quiz_1() -> list[QuestionDecision | QuizDecision]:
    return [question("demo-quiz-1-q1"), question("demo-quiz-1-q2"), quiz("demo-quiz-1")]


# ------------------------------------------------------------------- snapshots


def stored_question(
    candidate: Candidate, *, status: str = "draft", **overrides: Any
) -> StoredQuestion:
    shape = expected_question(candidate, ARTICLE_IDS[candidate.reference.article_number])
    fields: dict[str, Any] = {
        "id": uuid.uuid5(uuid.NAMESPACE_URL, candidate.candidate_key),
        **shape,
        "status": status,
        "reviewer_id": None,
        "reviewed_at": None,
    }
    return StoredQuestion(**{**fields, **overrides})


def stored_quiz(
    key: str, *, status: str = "draft", questions: tuple[StoredQuestion, ...] | None = None
) -> StoredQuiz:
    found = CANDIDATES.quiz(key)
    assert found is not None
    if questions is None:
        questions = tuple(stored_question(q) for q in found.questions)
    return StoredQuiz(
        uuid.uuid5(uuid.NAMESPACE_URL, key), found.title, found.topic, None, status, questions
    )


def snapshot(
    quizzes: dict[str, tuple[StoredQuiz, ...]] | None = None,
    *,
    verified: bool = True,
    source: bool = True,
) -> QuizSnapshot:
    if not source:
        return QuizSnapshot(source_id=None)
    articles = {
        number: StoredArticle(ARTICLE_IDS[number], True, verified, False) for number in ARTICLE_IDS
    }
    return QuizSnapshot(source_id=SOURCE_ID, articles=articles, quizzes=quizzes or {})


def loaded(**statuses: str) -> dict[str, tuple[StoredQuiz, ...]]:
    """Every candidate quiz stored as drafts (quiz key → status overrides allowed)."""
    return {
        q.title: (stored_quiz(q.key, status=statuses.get(q.key, "draft")),)
        for q in CANDIDATES.quizzes()
    }
