"""Learn lesson candidates — the substantive lessons the owner reviews (ADR 0013; REQ-REV-005).

``docs/content-review/learn_lesson_candidates.json`` holds each lesson for one Learn module
(by its order and title): an objective, sections (a heading, a plain-language paraphrase, the
verbatim quotes it relies on, and Part III references), and a note naming the source edition.
A lesson is reviewed separately from the module's grouping record: approving one never
approves the other. Nothing here reads or writes a database.

A reference names one clause and its first page; a clause printed across a page break also
names its last page (``pdf_page_end`` / ``printed_page_end``). A lesson's ``review_sha256`` is
the SHA-256 of its canonical JSON (defaults left out) and the cited Articles' committed text
fingerprints.

Checks (any one refuses the file): unique lesson keys and module slots; at least one section;
every reference to a Part III Article in the committed extraction, its pages (and range)
inside that Article's PDF and printed range and in order, the printed and PDF ranges the same
length; every quote found verbatim (whitespace-normalised) in a cited Article's text.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from scripts.part_iii.artifact import Artifact

CANDIDATES_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "content-review" / "learn_lesson_candidates.json"
)


class LessonCandidateError(Exception):
    """The candidate file cannot be used; nothing is delivered."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Reference(_Strict):
    article_number: str = Field(min_length=1)
    clause: str | None
    pdf_page: int = Field(ge=1)
    printed_page: int = Field(ge=1)
    pdf_page_end: int | None = None
    printed_page_end: int | None = None

    def pdf_range(self) -> tuple[int, int]:
        return self.pdf_page, self.pdf_page_end or self.pdf_page

    def printed_range(self) -> tuple[int, int]:
        return self.printed_page, self.printed_page_end or self.printed_page

    def label(self) -> str:
        """The PDF page(s): the approved PDF prints no page numbers (ADR 0018)."""
        low, high = self.pdf_range()
        pages = f"p. {low}" if low == high else f"pp. {low}–{high}"
        return f"Art. {self.article_number}{self.clause or ''}, PDF {pages}"


class Section(_Strict):
    """One readable section: short paragraphs, an optional list, and amendment notes kept
    apart from the core explanation (shown separately)."""

    heading: str = Field(min_length=1, max_length=200)
    paragraphs: tuple[str, ...] = Field(min_length=1)
    points: tuple[str, ...] = ()
    amendment_notes: tuple[str, ...] = ()
    quotes: tuple[str, ...]
    references: tuple[Reference, ...] = Field(min_length=1)

    def text(self) -> str:
        """Every word of the section, for review diffs."""
        return "\n".join((*self.paragraphs, *self.points, *self.amendment_notes))


class Lesson(_Strict):
    lesson_key: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    origin: Literal["ai_generated", "authored"]
    module_order_index: int = Field(ge=1, le=8)
    module_title: str = Field(min_length=1)
    version: str = Field(min_length=1, max_length=32)
    objective: str = Field(min_length=1)
    sections: tuple[Section, ...] = Field(min_length=1)
    note: str = Field(min_length=1)

    def articles(self) -> list[str]:
        return sorted({r.article_number for s in self.sections for r in s.references})

    def rendered_body(self) -> str:
        """The module ``body`` the app lays out, as blank-line separated blocks:
        ``## heading``; a paragraph; ``• item`` lines (a list); ``Sources: …``;
        ``Amendment note: …`` (shown apart from the explanation); ``Note: …`` (the source
        edition and the not-legal-advice statement)."""
        blocks: list[str] = []
        for s in self.sections:
            blocks.append(f"## {s.heading}")
            blocks += list(s.paragraphs)
            if s.points:
                blocks.append("\n".join(f"• {p}" for p in s.points))
            blocks.append("Sources: " + "; ".join(r.label() for r in s.references) + ".")
            blocks += [f"Amendment note: {n}" for n in s.amendment_notes]
        blocks.append(f"Note: {self.note}")
        return "\n\n".join(blocks)


class _File(_Strict):
    format: Literal[1]
    status: str
    lessons: tuple[Lesson, ...]


@dataclass(frozen=True)
class CandidateLesson:
    lesson: Lesson
    review_sha256: str


@dataclass(frozen=True)
class LessonSet:
    lessons: tuple[CandidateLesson, ...]
    file_sha256: str

    def by_key(self) -> dict[str, CandidateLesson]:
        return {c.lesson.lesson_key: c for c in self.lessons}

    def delivered_text(self) -> dict[int, tuple[str, str]]:
        """Module order → the (objective, body) a delivered lesson leaves on the module."""
        return {
            c.lesson.module_order_index: (c.lesson.objective, c.lesson.rendered_body())
            for c in self.lessons
        }


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def review_fingerprint(lesson: Lesson, part_iii: Artifact) -> str:
    texts = {n: part_iii.by_number()[n].text_sha256 for n in lesson.articles()}
    canonical = json.dumps(
        {
            "lesson": lesson.model_dump(mode="json", exclude_defaults=True),
            "article_text_sha256": texts,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def reference_problems(where: str, ref: Reference, part_iii: Artifact) -> list[str]:
    article = part_iii.by_number().get(ref.article_number)
    if article is None or article.omitted:
        return [f"{where} cites Article {ref.article_number}, not in the extraction"]
    problems = []
    for name, (low, high), (first, last) in (
        ("PDF", ref.pdf_range(), article.pdf_pages),
        ("reference", ref.printed_range(), article.printed_pages),
    ):
        if not first <= low <= high <= last:
            problems.append(
                f"{where}: Art. {ref.article_number}{ref.clause or ''} {name} pages "
                f"{low}-{high} outside {first}-{last} or out of order"
            )
    pdf, printed = ref.pdf_range(), ref.printed_range()
    if pdf[1] - pdf[0] != printed[1] - printed[0]:
        problems.append(f"{where}: PDF and printed ranges differ in length")
    return problems


def set_problems(lessons: tuple[Lesson, ...], part_iii: Artifact) -> list[str]:
    problems: list[str] = []
    keys = [lesson.lesson_key for lesson in lessons]
    if len(set(keys)) != len(keys):
        problems.append("duplicate lesson keys")
    slots = [lesson.module_order_index for lesson in lessons]
    if len(set(slots)) != len(slots):
        problems.append("two lessons for one module")
    articles = part_iii.by_number()
    for lesson in lessons:
        for index, section in enumerate(lesson.sections, start=1):
            where = f"{lesson.lesson_key}: section {index}"
            for ref in section.references:
                problems += reference_problems(where, ref, part_iii)
            text = " ".join(
                _normal(articles[r.article_number].official_text)
                for r in section.references
                if r.article_number in articles
            )
            problems += [
                f"{where}: quote not verbatim in its cited Articles"
                for quote in section.quotes
                if _normal(quote) not in text
            ]
    return problems


def read_lessons(part_iii: Artifact, path: Path = CANDIDATES_PATH) -> LessonSet:
    """The checked candidate file, or ``LessonCandidateError`` naming every problem."""
    try:
        raw = path.read_bytes()
        parsed = _File.model_validate_json(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        raise LessonCandidateError("the candidate file cannot be read as UTF-8 text") from None
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "file" for e in error.errors()})
        raise LessonCandidateError(f"the candidate file is invalid at {fields[:5]}") from None
    if problems := set_problems(parsed.lessons, part_iii):
        raise LessonCandidateError("; ".join(problems))
    return LessonSet(
        tuple(CandidateLesson(s, review_fingerprint(s, part_iii)) for s in parsed.lessons),
        hashlib.sha256(raw).hexdigest(),
    )
