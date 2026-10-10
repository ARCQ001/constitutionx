"""Page structure: body, headings, notes and paragraphs (ADR 0012, A3; H1–H6).

Each Part III page holds, top to bottom: body lines (about 9 pt), centred
sub-headings, and then the notes at its foot (7–8 pt). The printed page number,
where one is printed, is the last line.

- A **heading** is a centred line, or a line of omission asterisks standing
  alone (the omitted sub-heading "Right to Property", H6). Headings belong to
  no Article.
- A **note** starts at the left edge with its label — digits, usually followed
  by a full stop, or Symbol asterisks (H3) — and continues on indented lines.
  Labels restart on every page (H4), so a note is keyed by page and label.
- A **paragraph** starts on a line that is indented further than the line
  before it; or that opens with a clause label, "Provided", "Explanation" or an
  Article number and stands more than ``GAP_STRUCTURAL`` points further from
  the line before than the page's tightest line spacing; or, whatever it opens
  with, more than ``GAP_ALONE`` points further. On a new page, where no spacing
  can be compared, a structural opening away from the margin starts one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from scripts.part_iii.model import NOTE_MAX_SIZE, SYMBOL_STAR, Line, Run

HEADING_MIN_X = 100.0  # a centred line starts well right of every body indent
NOTE_LABEL_MAX_X = 40.0  # a note's first line starts at the left margin
PAGE_NUMBER_MAX_BASE = 30.0
MARGIN = 38.0
INDENT = 2.0
GAP_STRUCTURAL = 0.45
GAP_ALONE = 1.6

_STRUCTURAL = re.compile(r"^\[?(?:\(\w{1,4}\)|\d{1,3}[A-Z]{0,2}\.\s|Provided\b|Explanation\b)")
_NOTE_LABEL = re.compile(r"^\s*(\d{1,2})(\.?)(?=\s)")


class ExtractionError(Exception):
    """The pages do not have the structure the extractor relies on; nothing is written."""


@dataclass(frozen=True, slots=True)
class Note:
    """A note at the foot of a page: its label and its lines' runs."""

    page: int
    label: str
    lines: tuple[tuple[Run, ...], ...]
    label_without_stop: bool = False


@dataclass(frozen=True, slots=True)
class Block:
    """A heading line, or a paragraph of body lines, in reading order."""

    heading: bool
    lines: tuple[Line, ...]


@dataclass
class Page:
    """One page split into body and heading lines (in order) and its notes."""

    number: int
    items: list[tuple[bool, Line]] = field(default_factory=list)  # (is_heading, line)
    notes: dict[str, Note] = field(default_factory=dict)


def is_heading(line: Line) -> bool:
    text = line.plain
    asterisks_only = "*" in text and set(text) <= {"*", " "}
    return line.x0 >= HEADING_MIN_X or asterisks_only


def split_page(number: int, lines: Sequence[Line]) -> Page:
    """Classify a page's lines; the notes must all come after the body."""
    page = Page(number)
    note_lines: list[Line] = []
    for line in lines:
        if line.base < PAGE_NUMBER_MAX_BASE and line.plain.isdigit():
            continue
        if line.dominant_size < NOTE_MAX_SIZE:
            note_lines.append(line)
        elif note_lines:
            raise ExtractionError(f"PDF page {number}: body text below the notes")
        else:
            page.items.append((is_heading(line), line))
    page.notes = parse_notes(number, note_lines)
    return page


def note_label(line: Line) -> tuple[str, tuple[Run, ...], bool] | None:
    """A note's label, the runs after it, and whether the label lacks its stop."""
    runs = list(line.runs)
    first = next((run for run in runs if run.text.strip()), None)
    if first is None:
        return None
    if first.symbol and SYMBOL_STAR in first.text:
        rest = runs[runs.index(first) + 1 :]
        return "*" * first.text.count(SYMBOL_STAR), tuple(rest), False
    text = "".join(run.text for run in runs)
    match = _NOTE_LABEL.match(text)
    if match is None:
        return None
    return match.group(1), drop_chars(runs, match.end()), match.group(2) == ""


def drop_chars(runs: Iterable[Run], count: int) -> tuple[Run, ...]:
    """The runs without their first ``count`` characters."""
    kept: list[Run] = []
    for run in runs:
        if count >= len(run.text):
            count -= len(run.text)
            continue
        kept.append(Run(run.text[count:], run.size, run.bold, run.italic, run.symbol))
        count = 0
    return tuple(kept)


def parse_notes(page: int, lines: Sequence[Line]) -> dict[str, Note]:
    notes: dict[str, Note] = {}
    current: Note | None = None
    for line in lines:
        labelled = note_label(line) if line.x0 < NOTE_LABEL_MAX_X else None
        if labelled is not None:
            label, rest, no_stop = labelled
            if label in notes:
                raise ExtractionError(f"PDF page {page}: note {label} printed twice")
            current = Note(page, label, (rest,), no_stop)
        elif current is None:
            raise ExtractionError(f"PDF page {page}: note text before any note label")
        else:
            current = Note(
                page, current.label, (*current.lines, line.runs), current.label_without_stop
            )
        notes[current.label] = current
    return notes


def _min_gap(lines: Sequence[tuple[bool, Line]]) -> float | None:
    gaps = [
        upper.base - lower.base
        for (upper_heading, upper), (lower_heading, lower) in zip(lines, lines[1:], strict=False)
        if not (upper_heading or lower_heading) and upper.base - lower.base > 5
    ]
    return min(gaps) if gaps else None


def starts_paragraph(previous: Line | None, line: Line, min_gap: float | None) -> bool:
    if previous is None or line.x0 > previous.x0 + INDENT:
        return True
    structural = _STRUCTURAL.match(line.plain) is not None
    if line.page != previous.page:
        return structural and line.x0 > MARGIN
    if min_gap is None:
        return False
    gap = previous.base - line.base
    return (structural and gap > min_gap + GAP_STRUCTURAL) or gap > min_gap + GAP_ALONE


def blocks(pages: Sequence[Page]) -> list[Block]:
    """Headings and paragraphs across the pages, in reading order."""
    result: list[Block] = []
    current: list[Line] = []
    previous: Line | None = None
    for page in pages:
        min_gap = _min_gap(page.items)
        for heading, line in page.items:
            if heading:
                if current:
                    result.append(Block(False, tuple(current)))
                current, previous = [], None
                result.append(Block(True, (line,)))
                continue
            if starts_paragraph(previous, line, min_gap) and current:
                result.append(Block(False, tuple(current)))
                current = []
            current.append(line)
            previous = line
    if current:
        result.append(Block(False, tuple(current)))
    return result
