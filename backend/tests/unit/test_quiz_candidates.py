"""The quiz candidate reader — REQ-QZ-001/004, ADR 0014; without a database.

The prepared candidate file must read cleanly; every rule is then broken once, on a copy
written to a temporary file, and must be refused naming the candidate, never its content.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from scripts.quiz.candidates import CandidateError
from tests.unit.quiz_builders import (
    CANDIDATES,
    candidate_set,
    raw_records,
    rehash,
    write_records,
)


def test_the_prepared_file_holds_five_quizzes_of_two_questions() -> None:
    quizzes = CANDIDATES.quizzes()
    assert [q.key for q in quizzes] == [f"demo-quiz-{n}" for n in range(1, 6)]
    assert [len(q.questions) for q in quizzes] == [2, 2, 2, 2, 2]
    assert all(c.verification_status == "draft" for c in CANDIDATES.candidates)
    assert all(c.origin == "ai_generated" for c in CANDIDATES.candidates)
    assert len({q.membership_sha256 for q in quizzes}) == 5


def _refused(tmp_path: Path, records: list[dict[str, Any]], expected: str) -> str:
    with pytest.raises(CandidateError) as caught:
        candidate_set(write_records(tmp_path / "candidates.jsonl", records))
    message = str(caught.value)
    assert expected in message
    return message


def test_a_record_changed_without_its_fingerprint_is_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[0]["prompt"] = records[0]["prompt"] + " (edited)"
    message = _refused(tmp_path, records, "review_sha256 is not the record's fingerprint")
    assert "(edited)" not in message  # content never echoed


def test_two_correct_options_are_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[0]["correct_answer"] = {"option_ids": ["a", "b"]}
    _refused(tmp_path, [rehash(records[0]), *records[1:]], "exactly one correct option")


def test_a_correct_option_that_is_not_one_of_its_own_is_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[0]["correct_answer"] = {"option_ids": ["z"]}
    _refused(tmp_path, [rehash(records[0]), *records[1:]], "exactly one correct option")


def test_a_true_false_question_with_options_is_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[1]["options"] = {"options": [{"id": "a", "text": "x"}, {"id": "b", "text": "y"}]}
    _refused(tmp_path, [records[0], rehash(records[1]), *records[2:]], "has no options")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("article_number", "999"),
        ("article_title", "Another title"),
        ("article_text_sha256", "0" * 64),
        ("printed_page", 1),
    ],
)
def test_a_reference_unlike_the_committed_article_is_refused(
    tmp_path: Path, field: str, value: object
) -> None:
    records = raw_records()
    records[0]["reference"][field] = value
    message = _refused(tmp_path, [rehash(records[0]), *records[1:]], "demo-quiz-1-q1")
    assert "Article" in message


def test_another_source_is_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[0]["reference"]["source_sha256"] = "1" * 64
    _refused(tmp_path, [rehash(records[0]), *records[1:]], "not to the approved source")


@pytest.mark.parametrize(
    ("field", "value"),
    [("verification_status", "verified"), ("question_type", "article_match"), ("extra", 1)],
)
def test_a_claimed_review_an_unsupported_type_or_an_extra_field_is_refused(
    tmp_path: Path, field: str, value: object
) -> None:
    records = raw_records()
    records[0][field] = value
    _refused(tmp_path, [rehash(records[0]), *records[1:]], "candidate line 1: invalid")


def test_duplicates_are_refused(tmp_path: Path) -> None:
    records = raw_records()
    copy = dict(records[0], candidate_key="demo-quiz-1-q9")
    message = _refused(tmp_path, [*records, rehash(copy)], "the prompt duplicates demo-quiz-1-q1")
    assert "demo-quiz-1-q9" in message
    _refused(tmp_path, [*records, records[0]], "the candidate key repeats")


def test_a_quiz_key_with_two_titles_is_refused(tmp_path: Path) -> None:
    records = raw_records()
    records[1]["quiz_title"] = "Another title"
    _refused(tmp_path, [records[0], rehash(records[1]), *records[2:]], "another title or topic")


def test_a_blank_line_is_refused_by_number(tmp_path: Path) -> None:
    path = write_records(tmp_path / "candidates.jsonl", raw_records())
    path.write_text(path.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")
    with pytest.raises(CandidateError, match="candidate line 11: blank"):
        candidate_set(path)
