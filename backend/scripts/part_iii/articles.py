"""Part III Articles from page blocks (ADR 0012, A2, A3; REQ-CNT-010).

An Article starts at a paragraph opening with its number — after any marker
and opening bracket, so ``[^7]31D.`` and ``[^1]32A.`` are Articles 31D and 32A,
never "731D" or "132A" (H1). It runs until the next Article or heading. The
numbers must be exactly ``EXPECTED_NUMBERS``, in order.

``official_text`` is the Article as printed, number and heading included:
its paragraphs, one per line, then — if it carries any marker — a line
``---`` and one ``[^n]: <note>`` line per note. Markers are numbered from 1
in the order they first appear within the Article; a marker that appears again
on the same page is the same note (A3, H4).

The title (A2) is the bold heading after the number, without the full stop
(and the em dash, where the bold runs on to it) that closes it; for the three
omitted Articles, whose heading is not bold, it is
the table of contents' entry, which prints "—Omitted.".
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from scripts.part_iii.model import Line, Run, collapse
from scripts.part_iii.pages import Block, ExtractionError, Page
from scripts.part_iii.render import render, tight_joins

EXPECTED_NUMBERS = (
    *("12", "13", "14", "15", "16", "17", "18", "19", "20", "21", "21A", "22"),
    *("23", "24", "25", "26", "27", "28", "29", "30"),
    *("31", "31A", "31B", "31C", "31D", "32", "32A", "33", "34", "35"),
)
EXPECTED_OMITTED = frozenset({"31", "31D", "32A"})
PRINTED_PAGE_OFFSET = 31  # printed page = PDF page − 31 (ADR 0012)

_ARTICLE_START = re.compile(r"^\[?(\d{1,3}[A-Z]{0,2})\.\s")
_NUMBER_PREFIX = re.compile(r"^\[?\d{1,3}[A-Z]{0,2}\.\s*")
_OMISSION = "—Omitted by"


@dataclass
class Article:
    """One Article's paragraphs (each a tuple of lines), as segmented."""

    number: str
    paragraphs: list[tuple[Line, ...]] = field(default_factory=list)

    @property
    def lines(self) -> list[Line]:
        return [line for paragraph in self.paragraphs for line in paragraph]


@dataclass(frozen=True)
class Heading:
    """A sub-heading line and the notes its markers point to (no Article's)."""

    text: str
    page: int
    notes: tuple[str, ...]


def article_number(paragraph: Sequence[Line]) -> str | None:
    match = _ARTICLE_START.match(paragraph[0].plain)
    return match.group(1) if match else None


def segment(
    blocks: Sequence[Block], expected: Sequence[str] = EXPECTED_NUMBERS
) -> tuple[list[Article], list[Line]]:
    """The Articles, in order, and the heading lines between them."""
    articles: list[Article] = []
    headings: list[Line] = []
    current: Article | None = None
    for block in blocks:
        if block.heading:
            headings.append(block.lines[0])
            current = None
            continue
        number = article_number(block.lines)
        if number is not None:
            current = Article(number)
            articles.append(current)
        elif current is None:
            raise ExtractionError(f"PDF page {block.lines[0].page}: text outside any Article")
        current.paragraphs.append(block.lines)
    found = tuple(article.number for article in articles)
    if found != tuple(expected):
        raise ExtractionError(f"Article numbers {found} are not the expected {tuple(expected)}")
    return articles, headings


def bold_heading(paragraph: Sequence[Line]) -> str:
    """The bold text the paragraph opens with, number and trailing stop removed."""
    collected: list[str] = []
    for run in (run for line in paragraph for run in line.runs if not run.is_marker):
        if run.bold:
            collected.append(run.text)
        elif run.text.strip():
            break
    heading = _NUMBER_PREFIX.sub("", collapse("".join(collected)))
    return heading.removesuffix("—").rstrip().removesuffix(".").rstrip()


def is_omitted(article: Article) -> bool:
    return _OMISSION in collapse(" ".join(line.plain for line in article.paragraphs[0]))


@dataclass
class _Markers:
    """Assigns ``[^n]`` per Article in first-appearance order (A3)."""

    order: list[tuple[int, str]] = field(default_factory=list)

    def token(self, page: int, label: str) -> str:
        key = (page, label)
        if key not in self.order:
            self.order.append(key)
        return f"[^{self.order.index(key) + 1}]"


def _runs(paragraph: Sequence[Line]) -> list[tuple[int, Sequence[Run]]]:
    return [(line.page, line.runs) for line in paragraph]


def official_text(article: Article, pages: dict[int, Page], used: set[tuple[int, str]]) -> str:
    """REQ-CNT-010 text: paragraphs, then ``---`` and the notes in marker order."""
    markers = _Markers()
    body = [render(_runs(paragraph), markers.token) for paragraph in article.paragraphs]
    notes: list[str] = []
    for index, (page, label) in enumerate(markers.order, start=1):
        note = pages[page].notes.get(label)
        if note is None:
            raise ExtractionError(f"Article {article.number}: no note {label} on PDF page {page}")
        used.add((page, label))
        notes.append(f"[^{index}]: {render([(page, runs) for runs in note.lines])}")
    return "\n".join(body) + ("\n---\n" + "\n".join(notes) if notes else "")


def record(article: Article, text: str, toc_title: str) -> dict[str, object]:
    omitted = is_omitted(article)
    title = toc_title if omitted else bold_heading(article.paragraphs[0])
    if not title:
        raise ExtractionError(f"Article {article.number}: no heading found")
    pdf_pages = sorted({line.page for line in article.lines})
    return {
        "number": article.number,
        "part": "III",
        "chapter": None,
        "title": title,
        "official_text": text,
        "omitted": omitted,
        "source_pages": {
            "pdf": [pdf_pages[0], pdf_pages[-1]],
            "printed": [pdf_pages[0] - PRINTED_PAGE_OFFSET, pdf_pages[-1] - PRINTED_PAGE_OFFSET],
        },
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def heading_notes(
    headings: Sequence[Line], pages: dict[int, Page], used: set[tuple[int, str]]
) -> list[dict[str, object]]:
    """Notes on sub-headings: recorded in the manifest, never served (A3, H6)."""
    result: list[dict[str, object]] = []
    for line in headings:
        for label in line.markers:
            note = pages[line.page].notes.get(label)
            if note is None:
                raise ExtractionError(f"heading on PDF page {line.page}: no note {label}")
            used.add((line.page, label))
            result.append(
                {
                    "heading": line.plain,
                    "pdf_page": line.page,
                    "printed_page": line.page - PRINTED_PAGE_OFFSET,
                    "note": render([(line.page, runs) for runs in note.lines]),
                }
            )
    return result


def hyphen_joins(article: Article) -> list[str]:
    return [
        join
        for paragraph in article.paragraphs
        for join in tight_joins([line.runs for line in paragraph])
    ]
