"""The RAG eval set and the threshold chooser — REQ-TEST-003 (§36.4), REQ-RAG-003, ADR 0017."""

from __future__ import annotations

from app.ai.corpus import read_corpus
from scripts.calibrate_retrieval import best_threshold, read_questions


def test_the_eval_set_has_at_least_50_answerable_questions_on_indexed_articles() -> None:
    questions = read_questions()
    articles = {c.article for c in read_corpus().chunks.values()}
    answerable = [q for q in questions if q["kind"] == "answerable"]
    assert len(answerable) >= 50
    assert all(set(q["expected_articles"]) <= articles for q in answerable)
    assert {q["language"] for q in answerable} == {"en", "hi", "hinglish"}
    assert len({q["id"] for q in questions}) == len(questions)
    assert any(q["kind"] == "unanswerable" for q in questions)
    assert any(q["kind"] == "adversarial" for q in questions)


def test_the_threshold_separates_answerable_from_unanswerable() -> None:
    result = best_threshold([0.8, 0.75, 0.7, 0.66], [0.5, 0.45, 0.6])
    assert 0.6 < result["threshold"] <= 0.66
    assert result["balanced_accuracy"] == 1.0
