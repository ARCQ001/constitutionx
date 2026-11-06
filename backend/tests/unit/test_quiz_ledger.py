"""The quiz review ledger — REQ-QZ-004, REQ-REV-002–005; without a database.

Decisions are synthetic fixtures; the Content Reviewer's ledger is never written here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.quiz.ledger import QuizLedgerError, ledger_problems, read_quiz_ledger
from tests.unit.quiz_builders import CANDIDATES, NOW, publish_quiz_1, question, quiz


def _problems(*entries: object) -> list[str]:
    return ledger_problems(list(entries), CANDIDATES, NOW)  # type: ignore[arg-type]


def test_approving_both_questions_then_publishing_is_valid() -> None:
    assert ledger_problems(publish_quiz_1(), CANDIDATES, NOW) == []


def test_a_stale_question_or_quiz_decision_refuses_the_ledger() -> None:
    stale = question("demo-quiz-1-q1", review_sha256="0" * 64)
    assert any("stale: the candidate has changed" in p for p in _problems(stale))
    membership = quiz("demo-quiz-1", membership_sha256="0" * 64)
    found = _problems(question("demo-quiz-1-q1"), question("demo-quiz-1-q2"), membership)
    assert any("stale: the quiz's questions have changed" in p for p in found)


def test_an_approval_needs_every_check() -> None:
    entry = question(
        "demo-quiz-1-q1",
        checks={
            "one_correct_answer_matches_source": True,
            "accurate_and_not_misleading": True,
            "citation_correct": False,
        },
    )
    assert any("needs every check" in p for p in _problems(entry))


def test_publication_needs_every_question_approved_on_an_earlier_line() -> None:
    early = _problems(question("demo-quiz-1-q1"), quiz("demo-quiz-1"))
    assert any("publication needs every question" in p for p in early)
    rejected = _problems(
        question("demo-quiz-1-q1"),
        question("demo-quiz-1-q2", decision="rejected"),
        quiz("demo-quiz-1"),
    )
    assert any("publication needs every question" in p for p in rejected)


def test_sequence_rules() -> None:
    first = question("demo-quiz-1-q1", decision="changes_requested")
    later = question("demo-quiz-1-q1", reviewed_at="2026-10-16T10:00:00Z")
    assert _problems(first, later) == []
    after_approval = question(
        "demo-quiz-1-q1", decision="rejected", reviewed_at="2026-10-16T11:00:00Z"
    )
    assert any("after the approval" in p for p in _problems(later, after_approval))
    assert any("repeats the decision" in p for p in _problems(later, later))
    earlier = question("demo-quiz-1-q1", reviewed_at="2026-10-16T08:00:00Z")
    assert any("not reviewed after" in p for p in _problems(first, earlier))


def test_a_future_decision_and_an_unknown_candidate_are_refused() -> None:
    future = question("demo-quiz-1-q1", reviewed_at="2026-10-17T00:00:00Z")
    assert any("in the future" in p for p in _problems(future))
    unknown = question("demo-quiz-1-q1").model_copy(update={"candidate_key": "nope"})
    assert any("no candidate nope" in p for p in _problems(unknown))


def test_reading(tmp_path: Path) -> None:
    assert read_quiz_ledger(tmp_path / "absent.jsonl") == []
    good = tmp_path / "ledger.jsonl"
    good.write_text("".join(e.model_dump_json() + "\n" for e in publish_quiz_1()), encoding="utf-8")
    assert [e.kind for e in read_quiz_ledger(good)] == ["question", "question", "quiz"]
    blank = tmp_path / "blank.jsonl"
    blank.write_text(good.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(QuizLedgerError, match="line 4: blank"):
        read_quiz_ledger(blank)
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"kind": "question", "candidate_key": "x"}\n', encoding="utf-8")
    with pytest.raises(QuizLedgerError, match="quiz ledger line 1: invalid"):
        read_quiz_ledger(bad)
