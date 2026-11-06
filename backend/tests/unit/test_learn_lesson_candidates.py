"""Learn lesson candidate checks, page ranges and rendering (ADR 0013; REQ-REV-005). No database."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.learn_lesson.candidates import CANDIDATES_PATH, LessonCandidateError, read_lessons
from scripts.part_iii.artifact import read_artifact

PART_III = read_artifact()
COMMITTED: dict[str, Any] = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))


def write(tmp_path: Path, change: Any) -> Path:
    data = json.loads(json.dumps(COMMITTED))
    change(data["lessons"][0])
    path = tmp_path / "lessons.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def section(lesson: Any, heading_start: str) -> Any:
    return next(s for s in lesson["sections"] if s["heading"].startswith(heading_start))


def _quote(lesson: Any) -> None:
    section(lesson, "Article 22")["quotes"].append("shall be detained for ever")


def _range_out(lesson: Any) -> None:
    ref = section(lesson, "Article 22 — preventive")["references"][0]
    ref["pdf_page_end"], ref["printed_page_end"] = 45, 14


def _range_reversed(lesson: Any) -> None:
    ref = section(lesson, "Article 22 — preventive")["references"][0]
    ref["pdf_page_end"], ref["printed_page_end"] = 42, 11


def _range_mismatch(lesson: Any) -> None:
    section(lesson, "Article 22 — preventive")["references"][0]["printed_page_end"] = 12


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_quote, "quote not verbatim"),
        (_range_out, "outside"),
        (_range_reversed, "out of order"),
        (_range_mismatch, "differ in length"),
    ],
)
def test_a_bad_lesson_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(LessonCandidateError, match=message):
        read_lessons(PART_III, write(tmp_path, change))


def test_the_body_is_readable_sections_with_sources_and_separate_amendment_notes() -> None:
    body = read_lessons(PART_III).lessons[0].lesson.rendered_body()
    blocks = body.split("\n\n")
    assert blocks[0].startswith("## Article 19")
    assert any(b.startswith("• (a) freedom of speech") for b in blocks)  # a list, not a wall
    assert "Art. 22(4), PDF pp. 43–44" in body  # PDF pages: none are printed
    assert "Art. 19(1), PDF pp. 40–41" in body
    assert "printed" not in body
    notes = [b for b in blocks if b.startswith("Amendment note: ")]
    assert len(notes) == 2 and all("This edition records" in n for n in notes)
    assert blocks[-1].startswith("Note: ") and "edition as on 1 May 2026" in blocks[-1]
    assert "[^" not in body  # no raw extraction markers


def test_any_edit_changes_the_fingerprint(tmp_path: Path) -> None:
    def edit(lesson: Any) -> None:
        lesson["objective"] += " "

    committed = read_lessons(PART_III).lessons[0].review_sha256
    assert read_lessons(PART_III, write(tmp_path, edit)).lessons[0].review_sha256 != committed
