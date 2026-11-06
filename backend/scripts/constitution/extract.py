"""Full text of the whole Constitution, segmented by the reconciled inventory (Learn, 2026-10).

The inventory (``scripts.constitution.inventory``) fixes where every entry starts in the body:
the Preamble, each Part, Chapter and sub-heading, each Article, Schedule, Schedule part and
Appendix. A **unit** runs from its entry's start line to the line before the next located
start, on the body lines only; notes at the foot of each page are resolved through the markers
that point to them. Rendering is the Part III pipeline's own (``scripts.part_iii.render``),
so the rules are the same nine (``scripts.part_iii.pipeline.RULES``) plus the ones below, and
the reviewed Part III and Part V texts come out byte-identical (checked by ``--verify``).

Additional rules, each narrow and documented:

- A page's notes are the lines below the rule printed above them. On a page that prints no
  rule they start at the first line in small type that opens at the left margin with a note
  label (``1.``, ``2``, a Symbol asterisk, or plain ``*``/``**``) and after which every line is
  in small type. A page printed wholly in small type is all notes; note lines at the top of a
  page's notes with no label continue the last note of the nearest earlier page with notes
  (PDF 316–317: "(Foot-note Continue),—"). Small capitals (9 pt capitals with 7 pt letters, as in
  Chapter and Schedule-part headings) are body text.
- A Symbol-font asterisk printed at body size is written ``*`` (the glyph it shows).
- A plain asterisk printed at body size directly before a bracket or a number (``*[239A.``) is
  a note marker when the page has a note with that many asterisks.
- A superscript Symbol asterisk followed by plain superscript asterisks is one marker with that
  many asterisks when the page has such a note (PDF 395, "Ashokabari**"), as note labels are.
- A page number printed alone on the page's first or last line is not text, nor is the running
  head some pages print (``3 THE CONSTITUTION OF INDIA`` and ``(Part I.—Union and its
  territory)``).
- Lines that form a table or a form are not joined: a unit marked ``layout: "lines"`` keeps one
  printed line per text line (``LINE_UNITS``), and is queued for comparison with the page image.
- Paragraph indents are recorded per paragraph (0 = the margin) so the reader can show nesting;
  they are layout, not text.

Nothing is corrected. A unit the rules cannot render faithfully goes to the **exception queue**
with its pages and reason; its raw lines are kept for review and it blocks no other unit.

    python -m scripts.constitution.extract --pdf <approved PDF>            # write
    python -m scripts.constitution.extract --pdf <approved PDF> --verify   # compare, write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.constitution import structure
from scripts.constitution.corrections import (
    NOTE_LABEL_CORRECTIONS,
    OMISSION_EVIDENCE,
    ORPHAN_NOTE,
    SOURCE_GAPS,
    UNLABELLED_NOTES,
)
from scripts.constitution.inventory import OUTPUT_NAME as INVENTORY_NAME
from scripts.constitution.pages import footnote_rules
from scripts.part_iii.articles import bold_heading
from scripts.part_iii.grammar import NOTES_SEPARATOR, text_problems
from scripts.part_iii.model import MARKER_MAX_SIZE, NOTE_MAX_SIZE, SYMBOL_STAR, Line, Run
from scripts.part_iii.pages import (
    GAP_ALONE,
    GAP_STRUCTURAL,
    INDENT,
    MARGIN,
    NOTE_LABEL_MAX_X,
    ExtractionError,
    Note,
    drop_chars,
)
from scripts.part_iii.pdf import read_lines, verify_source
from scripts.part_iii.render import RenderError, render
from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR

OUTPUT_NAME = "constitution_text.jsonl"
EXCEPTIONS_NAME = "constitution_exceptions.json"
MANIFEST_KEY = "constitution_text"
EXTRACTOR_VERSION = "1"

_NOTE_LABEL = re.compile(r"^\s*(\d{1,2})(?:(\.)\s*(?=\S)|()(?=\s))")  # ``1.Art`` too
_STAR_LABEL = re.compile(r"^\s*(\*(?: ?\*){0,2})(?=\s*[A-Z\[(])")  # ``* *`` on PDF 395
_STRUCTURAL = re.compile(r"^\[?(?:\(\w{1,4}\)|\d{1,3}[A-Z]{0,3}\.\s|Provided\b|Explanation\b)")


# --- page model --------------------------------------------------------------------------


@dataclass
class PageSplit:
    number: int
    body: dict[int, Line] = field(default_factory=dict)  # raw line index → body line
    notes: dict[str, Note] = field(default_factory=dict)
    min_gap: float | None = None
    problems: list[str] = field(default_factory=list)
    continuation: list[tuple[Run, ...]] = field(default_factory=list)  # an earlier page's note


def _small(line: Line) -> bool:
    """Note-size type. Small capitals (9 pt capitals, 7 pt letters) start right of the
    note margin, so the left-margin test separates them from notes."""
    return line.dominant_size < NOTE_MAX_SIZE


def note_label(line: Line) -> tuple[str, tuple[Run, ...], bool] | None:
    """A note's label, the runs after it, and whether a numeric label lacks its stop."""
    runs = list(line.runs)
    first = next((run for run in runs if run.text.strip()), None)
    if first is None:
        return None
    if first.symbol and SYMBOL_STAR in first.text:
        # a Symbol asterisk, possibly followed by plain ones in the same small size (PDF 395
        # prints its second label as a Symbol asterisk and a plain one)
        at = runs.index(first)
        stars = first.text.count(SYMBOL_STAR)
        while (
            at + 1 < len(runs)
            and runs[at + 1].size <= first.size
            and runs[at + 1].text.strip(" *") == ""
            and runs[at + 1].text.strip()
        ):
            at += 1
            stars += runs[at].text.count("*")
        return "*" * stars, tuple(runs[at + 1 :]), False
    text = "".join(run.text for run in runs)
    match = _NOTE_LABEL.match(text) or _STAR_LABEL.match(text)
    if match is None:
        return None
    no_stop = match.re is _NOTE_LABEL and match.group(2) is None
    return match.group(1).replace(" ", ""), drop_chars(runs, match.end()), no_stop


def _is_folio(index: int, count: int, line: Line) -> bool:
    return line.plain.isdigit() and index in (0, count - 1) and len(line.plain) <= 3


def _labelled(
    line: Line, margin: float = NOTE_LABEL_MAX_X
) -> tuple[str, tuple[Run, ...], bool] | None:
    """A note's first line: small type, a label, at the notes' left margin."""
    return note_label(line) if _small(line) and line.x0 < margin else None


def _notes_start(lines: Sequence[Line], rule: float | None) -> int:
    """Index of the page's first note line (``len(lines)`` when it has none).

    Below the printed rule where there is one; otherwise the first labelled small line after
    which every line is small (a table printed at body size is never taken for notes).
    """
    if lines and not any(not _small(line) for line in lines):
        return 0  # a page of notes only (PDF 316-317 continue a note from PDF 315)
    if rule is not None:
        return next((i for i, line in enumerate(lines) if line.base < rule), len(lines))
    for i, line in enumerate(lines):
        if _labelled(line) is not None and all(_small(rest) for rest in lines[i:]):
            return i
    return len(lines)


_RUNNING_HEAD = re.compile(r"^\d{1,3} THE CONSTITUTION OF INDIA$")
_RUNNING_HEAD_PART = re.compile(r"^\((?:Part [IVXL]+[A-Z]?\.?—.*|.* Schedule)\)$")


def _running_head(lines: Sequence[Line]) -> set[int]:
    """The header some pages print above the text (PDF 34: ``3 THE CONSTITUTION OF INDIA`` and
    ``(Part I.—Union and its territory)``): page furniture, not text."""
    if not lines or not _RUNNING_HEAD.match(lines[0].plain):
        return set()
    head = {0}
    if len(lines) > 1 and _RUNNING_HEAD_PART.match(lines[1].plain):
        head.add(1)
    return head


def split_page(number: int, lines: Sequence[Line], rule: float | None = None) -> PageSplit:
    page = PageSplit(number)
    head = _running_head(lines)
    kept = [
        (i, line)
        for i, line in enumerate(lines)
        if i not in head and not _is_folio(i, len(lines), line)
    ]
    first_note = _notes_start([line for _, line in kept], rule)
    current: Note | None = None
    # below a rule the notes may be indented as a block (the Sixth Schedule's start at 48 pt):
    # a label opens a line at the block's own left margin
    note_lines = [line for _, line in kept[first_note:]]
    margin = (
        min((ln.x0 for ln in note_lines), default=0.0) + 4 if rule is not None else NOTE_LABEL_MAX_X
    )
    starts = 0
    for at, (index, line) in enumerate(kept):
        if at < first_note:
            page.body[index] = line
            continue
        labelled = _labelled(line, margin)
        unlabelled = next(
            (lab for (pg, opening), lab in UNLABELLED_NOTES.items()
             if pg == number and line.plain.startswith(opening)),
            None,
        )  # fmt: skip
        if unlabelled is not None:
            labelled = (unlabelled, line.runs, False)
        if labelled is not None:
            label, rest, no_stop = labelled
            label = NOTE_LABEL_CORRECTIONS.get((number, starts), label)
            starts += 1
            if label in page.notes:
                page.problems.append(f"note {label} printed twice")
            current = Note(number, label, (rest,), no_stop)
            page.notes[label] = current
        elif current is None:
            page.continuation.append(line.runs)  # continues the last note of an earlier page
        else:
            current = Note(number, current.label, (*current.lines, line.runs),
                           current.label_without_stop)  # fmt: skip
            page.notes[current.label] = current
    page.min_gap = _min_gap(list(page.body.values()))
    return page


def _join_continuations(pages: Mapping[int, PageSplit], order: Sequence[int]) -> None:
    """Unlabelled note lines at the top of a page's notes continue the last note of the nearest
    earlier page with notes ("(Foot-note Continue),—" on PDF 316)."""
    last: Note | None = None
    for number in order:
        page = pages[number]
        if page.continuation:
            if last is None:
                page.problems.append("note text before any label, and no earlier note")
            else:
                joined = Note(last.page, last.label, (*last.lines, *page.continuation),
                              last.label_without_stop)  # fmt: skip
                pages[last.page].notes[last.label] = joined
                last = joined
        if page.notes:
            last = list(page.notes.values())[-1]


def _min_gap(lines: Sequence[Line]) -> float | None:
    gaps = [
        upper.base - lower.base
        for upper, lower in zip(lines, lines[1:], strict=False)
        if upper.base - lower.base > 5
    ]
    return min(gaps) if gaps else None


LIST_INDENT = 66.0  # a first line deeper than a clause's (60): "(a)" items open at 72
HANG_STEPS = 26.0  # a list item wraps one or two 12 pt steps left of its first line
HANG_WRAP = 32.0  # Eleventh and Twelfth Schedule entries wrap 30 pt to the right
PROSE_X0 = 100.0  # the deepest printed indent is 96; a line starting further right is centred
_LIST_LABEL = re.compile(r"^\[?\(\w{1,4}\)")  # "(a)", "[(b)", "(iii)"
_ITEM_LABEL = re.compile(r"^\[?(?:\(\w{1,4}\)|\d{1,3}[A-Z]{0,3}\.\s)")  # or "14. " entries
_ITEM_END = re.compile(r"[.;:\]]\s*$")  # an item that is finished, not "—", "," or "and"
_ENDED = re.compile(r"(?:[.;:,—\]”’\"*]|\b(?:and|or))\s*$")  # a line that can end a paragraph
_MID_SENTENCE = re.compile(r"\b(?:clause|clauses|article|articles|sub-clause|sub-clauses)\s*$")


def _prose(line: Line) -> bool:
    """A line of running text, not a heading: not centred and not in capitals ("PART I",
    "PREAMBLE", "C.O. 272")."""
    return line.x0 <= PROSE_X0 and any(c.islower() for c in line.plain)


def _in_list_item(
    current: Sequence[Line], previous: Line, label: re.Pattern[str] = _LIST_LABEL
) -> bool:
    """The paragraph so far is a list item opened deeper than a clause ("(a)" at 72, or with
    ``_ITEM_LABEL`` also a numbered entry) and its last line is indented."""
    return (
        bool(current)
        and current[0].x0 > LIST_INDENT
        and label.match(current[0].plain) is not None
        and previous.x0 > MARGIN + INDENT
    )


def _hanging_wrap(current: Sequence[Line], previous: Line, line: Line) -> bool:
    """An entry's first line, opened by its label and broken mid-sentence, wrapping to a hanging
    indent: "13. Roads, … other means of" then "communication." 30 pt in (PDF 380)."""
    return (
        len(current) == 1
        and line.page == previous.page
        and line.x0 - previous.x0 <= HANG_WRAP
        and _ITEM_LABEL.match(previous.plain) is not None
        and _STRUCTURAL.match(line.plain) is None
        and _prose(previous)
        and _ENDED.search(previous.plain) is None
    )


def _sibling(current: Sequence[Line], previous: Line, line: Line) -> bool:
    """A labelled line at the same indent as the labelled first line of the paragraph so far,
    after an item that can end: the next item of the same list ("(b) …; and" then "(c)" on
    PDF 158; Eleventh Schedule entries "13." … "14." on PDF 380)."""
    head = next((c for c in current if _ITEM_LABEL.match(c.plain)), None)
    return (
        head is not None
        and abs(line.x0 - head.x0) <= INDENT
        and _ITEM_LABEL.match(line.plain) is not None
        and _ENDED.search(previous.plain) is not None
    )


def _closes_item(current: Sequence[Line], previous: Line, line: Line) -> bool:
    """A labelled line at a clause's indent after a finished item starts a new paragraph
    ("(b) in other States, one House." then "(2) Where", PDF 107). Not after "—": that is a
    run-in heading wrapping ("8. … taxes.—" then "(1) The Regional Council", PDF 323)."""
    return (
        line.x0 > MARGIN
        and _ITEM_END.search(previous.plain) is not None
        and _in_list_item(current, previous, _ITEM_LABEL)
    )


def _reference_gap(
    current: Sequence[Line], previous: Line, line: Line, min_gap: float, above: float | None
) -> float:
    """The line spacing an unlabelled line's gap is measured against: the paragraph's own
    leading once it has two lines, the gap above a list item's opener for its first wrapped
    line (one or two steps left of the opener), and otherwise the page's smallest gap."""
    if len(current) > 1 and current[-2].page == previous.page:
        return max(min_gap, current[-2].base - previous.base)
    step = previous.x0 - line.x0
    if len(current) == 1 and previous.x0 > MARGIN + INDENT and INDENT < step <= HANG_STEPS:
        return max(min_gap, above or 0.0)
    return min_gap


def _starts_paragraph(
    previous: Line | None,
    line: Line,
    min_gap: float | None,
    current: Sequence[Line] = (),
    above: float | None = None,
) -> bool:
    """The Part III rule (``scripts.part_iii.pages.starts_paragraph``) with suffixes to 3, and
    two refinements for pages that space list items more loosely than prose (PDF 81: 11.5 pt
    against 9.8): an unlabelled line breaks only on a gap clearly wider than its paragraph's
    own spacing (``_reference_gap``), and an unlabelled line back at the margin straight after
    an indented list-item line is the list's tail (PDF 92: article 131 "if and in so far")."""
    if previous is None:
        return True
    if line.x0 > previous.x0 + INDENT:
        return not _hanging_wrap(current, previous, line)
    structural = _STRUCTURAL.match(line.plain) is not None
    if line.page != previous.page:
        return structural and line.x0 > MARGIN
    if structural and line.x0 <= MARGIN and _MID_SENTENCE.search(previous.plain):
        return False  # a wrapped "clause\n(1) is in operation" (PDF 249, article 360(3))
    if min_gap is None:
        return False
    gap = previous.base - line.base
    if structural:  # "(b) in other States, one House." then "(2) Where" (PDF 107, article 168)
        return (
            gap > min_gap + GAP_STRUCTURAL
            or _closes_item(current, previous, line)
            or _sibling(current, previous, line)
        )
    if line.x0 <= MARGIN and _in_list_item(current, previous):
        return True
    if _prose(previous) and not _ENDED.search(previous.plain):
        return False  # mid-sentence: "Council of every State having such Council shall, as" ...
    return gap > _reference_gap(current, previous, line, min_gap, above) + GAP_ALONE


_ATTACHED_STAR = re.compile(r"(?<!\S)(\*{1,3})(?=[\[\w])")


def _symbol_asterisks(line: Line, notes: Mapping[str, Note]) -> Line:
    """A Symbol-font asterisk printed at body size: the marker of the page's note with that
    many asterisks if there is one (PDF 326 opens a ``* * * *`` row with it), otherwise the
    asterisk it shows (the glyph is decoded, not corrected). Superscripts stay markers."""
    if not any(r.symbol and SYMBOL_STAR in r.text and not r.is_marker for r in line.runs):
        return line
    runs: list[Run] = []
    for r in line.runs:
        if not (r.symbol and SYMBOL_STAR in r.text and not r.is_marker):
            runs.append(r)
        elif r.text.strip() == SYMBOL_STAR * r.text.count(SYMBOL_STAR) and (
            "*" * r.text.count(SYMBOL_STAR) in notes
        ):
            runs.append(Run(SYMBOL_STAR * r.text.count(SYMBOL_STAR), 6.0, symbol=True))
        else:
            runs.append(Run(r.text.replace(SYMBOL_STAR, "*"), r.size, r.bold, r.italic, False))
    return Line(line.page, line.x0, line.base, tuple(runs))


def _joined_star_markers(line: Line, notes: Mapping[str, Note]) -> Line:
    """A superscript Symbol asterisk followed directly by plain superscript asterisks is one
    marker, as the note labels on the same page are (PDF 395 prints "Ashokabari**" as a Symbol
    asterisk and a plain one, pointing to its note "**"), when the page has a note with that
    many asterisks."""
    runs = list(line.runs)
    for i, run in enumerate(runs[:-1]):
        nxt = runs[i + 1]
        if not (run.is_marker and run.symbol and SYMBOL_STAR in run.text):
            continue
        if nxt.symbol or nxt.size > MARKER_MAX_SIZE or not nxt.text.strip() or nxt.text.strip(" *"):
            continue
        stars = run.text.count(SYMBOL_STAR) + nxt.text.count("*")
        if "*" * stars not in notes:
            continue
        runs[i : i + 2] = [Run(SYMBOL_STAR * stars, run.size, symbol=True)]
        return Line(line.page, line.x0, line.base, tuple(runs))
    return line


def _star_markers(line: Line, notes: Mapping[str, Note]) -> Line:
    """A plain asterisk printed at body size and attached to what follows (``*[239A.``,
    ``*Puducherry``, ``*four thousand``) is a marker when the page has a note with that many
    asterisks. Spaced asterisks (``* * *``, printed omissions) are never markers."""
    runs = list(line.runs)
    for i, run in enumerate(runs):
        if run.is_marker or run.symbol:
            continue
        match = _ATTACHED_STAR.search(run.text)
        if match is None or match.group(1) not in notes:
            continue
        before, after = run.text[: match.start()], run.text[match.end() :]
        marker = Run(SYMBOL_STAR * len(match.group(1)), 6.0, symbol=True)
        pieces = [Run(before, run.size, run.bold, run.italic)] if before else []
        pieces.append(marker)
        if after:
            pieces.append(Run(after, run.size, run.bold, run.italic))
        runs[i : i + 1] = pieces
        return Line(line.page, line.x0, line.base, tuple(runs))
    return line


# --- units ---------------------------------------------------------------------------------


@dataclass
class Unit:
    entry: Mapping[str, Any]
    lines: list[Line]
    omitted_headings: list[Line] = field(default_factory=list)


def _omitted_heading(line: Line, notes: Mapping[str, Note]) -> bool:
    """A line of asterisks alone whose note says a sub-heading was omitted (PDF 47: "Right to
    Property"): a heading, not text, as in the Part III pipeline (``pages.is_heading``)."""
    text = line.plain
    if not text or set(text) - {"*", " "} or not line.markers:
        return False
    note = notes.get(line.markers[0])
    return note is not None and render([(line.page, r) for r in note.lines]).startswith(
        "Sub-heading"
    )


def units(inventory: Mapping[str, Any], pages: Mapping[int, PageSplit]) -> list[Unit]:
    """Each located entry's body lines, from its start to the next located start."""
    located = [e for e in inventory["entries"] if e["body"] is not None]
    located.sort(key=lambda e: (e["body"]["pdf_page"], e["body"]["line"], e["order"]))
    last_page = int(inventory["source"]["pdf_pages"])
    result: list[Unit] = []
    for at, entry in enumerate(located):
        start = (entry["body"]["pdf_page"], entry["body"]["line"])
        nxt = located[at + 1]["body"] if at + 1 < len(located) else None
        stop = (nxt["pdf_page"], nxt["line"]) if nxt else (last_page + 1, 0)
        unit = Unit(entry, [])
        for number in range(start[0], min(stop[0], last_page) + 1):
            notes = pages[number].notes
            for index, line in sorted(pages[number].body.items()):
                if not start <= (number, index) < stop:
                    continue
                if _omitted_heading(line, notes):
                    unit.omitted_headings.append(line)
                    continue
                line = _joined_star_markers(line, notes)
                unit.lines.append(_symbol_asterisks(_star_markers(line, notes), notes))
        result.append(unit)
    return result


def paragraphs(lines: Sequence[Line], pages: Mapping[int, PageSplit]) -> list[tuple[Line, ...]]:
    result: list[tuple[Line, ...]] = []
    current: list[Line] = []
    previous: Line | None = None
    above: float | None = None  # the gap between the previous line and the one before it
    for line in lines:
        if _starts_paragraph(previous, line, pages[line.page].min_gap, current, above) and current:
            result.append(tuple(current))
            current = []
        same_page = previous is not None and previous.page == line.page
        above = previous.base - line.base if same_page and previous else None
        current.append(line)
        previous = line
    if current:
        result.append(tuple(current))
    return result


def indent_level(x0: float) -> int:
    """0 at the margin or the first-line indent (≤ 62 pt); then one level per 12 pt from 66 pt
    (sub-clauses at 70–74 pt are 1, items at 84 pt are 2, deeper forms 3 and more)."""
    return 0 if x0 <= 62 else min(5, 1 + int(max(0.0, x0 - 66) // 12))


# --- rendering ---------------------------------------------------------------------------


@dataclass
class _Markers:
    order: list[tuple[int, str]] = field(default_factory=list)

    def token(self, page: int, label: str) -> str:
        key = (page, label)
        if key not in self.order:
            self.order.append(key)
        return f"[^{self.order.index(key) + 1}]"


def _runs(paragraph: Sequence[Line]) -> list[tuple[int, Sequence[Run]]]:
    return [(line.page, line.runs) for line in paragraph]


def render_unit(
    paras: Sequence[Sequence[Line]],
    pages: Mapping[int, PageSplit],
    used: set[tuple[int, str]],
    orphans: set[tuple[int, str]],
    *,
    by_line: bool,
) -> str:
    markers = _Markers()
    if by_line:
        body = [render([(line.page, line.runs)], markers.token) for p in paras for line in p]
    else:
        body = [render(_runs(paragraph), markers.token) for paragraph in paras]
    body = [text for text in body if text]
    notes: list[str] = []
    for index, (page, label) in enumerate(markers.order, start=1):
        note = pages[page].notes.get(label)
        used.add((page, label))
        if note is None:  # the page prints the marker but no note (``corrections``)
            orphans.add((page, label))
            notes.append(f"[^{index}]: {ORPHAN_NOTE.format(page=page)}")
            continue
        notes.append(f"[^{index}]: {render([(page, runs) for runs in note.lines])}")
    return "\n".join(body) + ("\n---\n" + "\n".join(notes) if notes else "")


#: Units printed as tables or forms, kept one printed line per text line (see the docstring).
LINE_UNITS = frozenset(
    {
        "schedule_part:first/I",
        "schedule_part:first/II",
        "schedule:fourth",
        "schedule:eighth",
        "appendix:I",
    }
)


_STACKED = re.compile(r"^(?:solemnly affirm|affirm)[\s,.;—]*$")
_LEADERS = re.compile(r"\S (?:\.\.|……|\.\.\.\.+) ")


def visual_check_reasons(text: str, by_line: bool) -> list[str]:
    """Why a complete unit still needs comparing with the page image, if it does."""
    reasons = []
    if by_line:
        reasons.append("table or form printed in columns; kept one printed line per text line")
    body = text.partition(NOTES_SEPARATOR)[0].split("\n")
    if any(_LEADERS.search(paragraph) for paragraph in body):
        reasons.append("table rows printed with leader dots (salaries, rates); kept as printed")
    if any(_STACKED.match(paragraph) for paragraph in body):
        reasons.append(
            "oath alternatives printed stacked ('swear in the name of God' over 'solemnly "
            "affirm'); kept in printed line order"
        )
    return reasons


def _letters(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def _title(entry: Mapping[str, Any], paras: Sequence[Sequence[Line]]) -> str:
    """The display title, one rule for the whole corpus (ADR 0012, A2, extended by ADR 0019):
    an Article with text takes its body's bold heading without the closing stop; an omitted
    Article takes its contents entry as printed, ``—Omitted.`` included ("[238. Omitted.]"
    gives "Omitted."). Both printed titles are kept beside it."""
    if entry["kind"] != "article":
        return str(entry["title"] or entry["ident"])
    if entry["legal_status"] == "omitted" or not paras:
        return str(entry["contents_printed"]).lstrip("[").strip()
    heading = bold_heading(paras[0])
    printed = str(entry.get("body_title") or "").removesuffix(".")
    if printed and _letters(heading) != _letters(printed):
        # the bold runs split oddly ("[43A" alone; "243 ZI." with a space): the printed heading
        return printed
    return heading or str(entry.get("body_title") or entry["title"]).removesuffix(".")


def _span(lines: Sequence[Line], entry: Mapping[str, Any]) -> list[int]:
    pdf = sorted({line.page for line in lines}) or [entry["body"]["pdf_page"]]
    return [pdf[0], pdf[-1]]


def build_record(
    unit: Unit,
    pages: Mapping[int, PageSplit],
    used: set[tuple[int, str]],
    orphans: set[tuple[int, str]],
    printed: Mapping[str, int],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    entry = unit.entry
    key = str(entry["key"])
    paras = paragraphs(unit.lines, pages)
    by_line = key in LINE_UNITS
    local: set[tuple[int, str]] = set()
    try:
        text = render_unit(paras, pages, local, orphans, by_line=by_line) if paras else ""
    except (ExtractionError, RenderError) as error:
        return None, _exception(unit, f"render: {error}")
    problems = text_problems(text) if text else []
    if problems:
        return None, _exception(unit, f"grammar: {problems[:3]}")
    used |= local
    heading_notes = []
    for line in unit.omitted_headings:
        for label in line.markers:
            note = pages[line.page].notes[label]
            used.add((line.page, label))
            heading_notes.append(
                {"pdf_page": line.page, "printed": line.plain,
                 "note": render([(line.page, r) for r in note.lines])}
            )  # fmt: skip
    span = _span(unit.lines, entry)
    record: dict[str, Any] = {
        "key": key,
        "kind": entry["kind"],
        "ident": entry["ident"],
        "number": entry["ident"] if entry["kind"] == "article" else None,
        "part": entry["part"],
        "chapter": entry["chapter"],
        "title": _title(entry, paras),
        "contents_title": entry["title"],
        "body_title": entry.get("body_title"),
        "legal_status": entry["legal_status"],
        "official_text": text,
        "layout": "lines" if by_line else "paragraphs",
        "indents": (
            [indent_level(line.x0) for p in paras for line in p if line.plain]
            if by_line
            else [indent_level(p[0].x0) for p in paras]
        ),
        "source_pages": {
            "pdf": span,
            "printed_on_page": {p: n for p, n in printed.items() if span[0] <= int(p) <= span[1]},
        },
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "omitted_headings": heading_notes,
        "unanchored_notes": [],
        "orphan_markers": sorted([p, lab] for p, lab in local if pages[p].notes.get(lab) is None),
        "extraction_status": "source_defect"
        if key in SOURCE_GAPS
        else _status(entry, visual_check_reasons(text, by_line)),
        "visual_check": visual_check_reasons(text, by_line),
        "source_gaps": SOURCE_GAPS.get(key, []),
        "structure": None,  # the eleven layout units get one (scripts.constitution.structure)
    }
    if len(record["indents"]) != (text.partition("\n---\n")[0].count("\n") + 1 if text else 0):
        record["indents"] = None  # a paragraph rendered empty: no reliable alignment
    return record, None


def _status(entry: Mapping[str, Any], reasons: Sequence[str]) -> str:
    """complete | omitted_as_published | needs_visual_check, or source_defect where the edition
    omits words (``SOURCE_GAPS``) — never "reviewed": that is the
    review ledger's to say)."""
    if entry["legal_status"] == "omitted":
        return "omitted_as_published"
    return "needs_visual_check" if reasons else "complete"


def _exception(unit: Unit, reason: str) -> dict[str, Any]:
    pages = sorted({line.page for line in unit.lines})
    return {
        "key": unit.entry["key"],
        "pdf_pages": [pages[0], pages[-1]] if pages else [unit.entry["body"]["pdf_page"]] * 2,
        "reason": reason,
        "status": "queued",
        "raw_lines": [line.plain for line in unit.lines],
    }


# --- whole run ----------------------------------------------------------------------------


@dataclass
class Extracted:
    records: list[dict[str, Any]]
    exceptions: list[dict[str, Any]]
    unused_notes: list[dict[str, Any]]
    orphan_markers: list[tuple[int, str]]


def extract(
    pdf: Path,
    inventory: Mapping[str, Any],
    lines: Mapping[int, Sequence[Line]] | None = None,
    rules: Mapping[int, float] | None = None,
) -> Extracted:
    """Records, the exception queue, notes no unit uses and markers with no printed note."""
    total = int(inventory["source"]["pdf_pages"])
    first = int(inventory["source"]["body_first_pdf_page"])
    body_pages = tuple(range(first, total + 1))
    from_pdf = lines is None or rules is None
    if lines is None or rules is None:
        verify_source(pdf)
        lines = read_lines(pdf, body_pages)
        rules = footnote_rules(pdf, body_pages)
    pages = {n: split_page(n, lines[n], rules.get(n)) for n in body_pages}
    _join_continuations(pages, body_pages)
    used: set[tuple[int, str]] = set()
    orphans: set[tuple[int, str]] = set()
    records: list[dict[str, Any]] = []
    queue: list[dict[str, Any]] = []
    for unit in units(inventory, pages):
        record, problem = build_record(
            unit, pages, used, orphans, inventory["printed_page_numbers"]
        )
        if record is not None:
            records.append(record)
        if problem is not None:
            queue.append(problem)
    for page in pages.values():
        for reason in page.problems:
            queue.append({"key": None, "pdf_pages": [page.number] * 2, "reason": reason,
                          "status": "queued", "raw_lines": []})  # fmt: skip
    _attach_unanchored(records, pages, used)
    records += _unprinted_omissions(inventory, records)
    if from_pdf:  # synthetic test lines carry no page geometry for the structured layouts
        structure.apply(pdf, records, pages)
    unused = [
        {
            "pdf_page": page.number,
            "label": label,
            "note": render([(page.number, r) for r in note.lines]),
        }
        for page in pages.values()
        for label, note in sorted(page.notes.items())
        if (page.number, label) not in used
    ]
    return Extracted(records, queue, unused, sorted(orphans))


def _attach_unanchored(
    records: Sequence[dict[str, Any]], pages: Mapping[int, PageSplit], used: set[tuple[int, str]]
) -> None:
    """A note no marker points to, on a page only one unit occupies, is kept with that unit
    (PDF 142: Part VII's omission note) — beside its text, never inside it."""
    for page in pages.values():
        holders = [
            r
            for r in records
            if r["source_pages"]["pdf"][0] <= page.number <= r["source_pages"]["pdf"][1]
        ]
        if len(holders) != 1:
            continue
        for label, note in sorted(page.notes.items()):
            if (page.number, label) in used:
                continue
            used.add((page.number, label))
            holders[0]["unanchored_notes"].append(
                {"pdf_page": page.number, "label": label,
                 "note": render([(page.number, r) for r in note.lines])}
            )  # fmt: skip


def _unprinted_omissions(
    inventory: Mapping[str, Any], records: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Records for omitted entries the body prints no text for, with the source's evidence."""
    by_key = {r["key"]: r for r in records}
    result: list[dict[str, Any]] = []
    for entry in inventory["entries"]:
        if entry["body"] is not None:
            continue
        if entry["legal_status"] != "omitted" or entry["key"] not in OMISSION_EVIDENCE:
            raise ExtractionError(f"{entry['key']}: unlocated and without omission evidence")
        holder_key, needle = OMISSION_EVIDENCE[entry["key"]]
        holder = by_key[holder_key]
        notes = [n["note"] for n in holder["unanchored_notes"]] + [
            line for line in holder["official_text"].partition(NOTES_SEPARATOR)[2].split(chr(10))
        ]
        evidence = next((n for n in notes if needle in n), None)
        if evidence is None:
            raise ExtractionError(f"{entry['key']}: no note containing {needle!r} in {holder_key}")
        result.append(
            {
                "key": entry["key"], "kind": entry["kind"], "ident": entry["ident"],
                "number": entry["ident"] if entry["kind"] == "article" else None,
                "part": entry["part"], "chapter": entry["chapter"],
                "title": str(entry["contents_printed"]).lstrip("[").strip() or entry["ident"],
                "contents_title": entry["title"],
                "body_title": None, "legal_status": "omitted", "official_text": "",
                "layout": "paragraphs", "indents": [],
                "source_pages": {"pdf": holder["source_pages"]["pdf"], "printed_on_page": {}},
                "text_sha256": hashlib.sha256(b"").hexdigest(),
                "omitted_headings": [], "unanchored_notes": [], "orphan_markers": [],
                "extraction_status": "omitted_as_published",
                "visual_check": [], "source_gaps": [], "structure": None,
                "omission_evidence": {
                    "contents_pdf_page": entry["contents_pdf_page"],
                    "note_in": holder_key,
                    "note": re.sub(r"^\[\^\d+\]: ", "", evidence),
                },
            }
        )  # fmt: skip
    return result


def _order(
    records: Iterable[Mapping[str, Any]], inventory: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    rank = {e["key"]: e["order"] for e in inventory["entries"]}
    return sorted(records, key=lambda r: rank[r["key"]])


def serialise(records: Iterable[Mapping[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n" for r in records
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="compare; write nothing")
    args = parser.parse_args(argv)
    inventory = json.loads((PROCESSED_DIR / INVENTORY_NAME).read_text(encoding="utf-8"))
    found = extract(args.pdf, inventory)
    records, queue, unused = found.records, found.exceptions, found.unused_notes
    data = serialise(_order(records, inventory))
    report = {
        "extractor_version": EXTRACTOR_VERSION,
        "exceptions": queue,
        "unused_notes": unused,
        "orphan_markers": [{"pdf_page": p, "label": lab} for p, lab in found.orphan_markers],
    }
    report_bytes = (
        json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    ).encode()
    sys.stdout.write(
        f"records {len(records)}, exceptions {len(queue)}, unused notes {len(unused)}\n"
    )
    out, exc = PROCESSED_DIR / OUTPUT_NAME, PROCESSED_DIR / EXCEPTIONS_NAME
    if args.verify:
        same = out.exists() and out.read_bytes() == data and exc.read_bytes() == report_bytes
        sys.stdout.write("up to date\n" if same else "DIFFERS from the committed files\n")
        return 0 if same else 1
    out.write_bytes(data)
    exc.write_bytes(report_bytes)
    manifest_path = PROCESSED_DIR / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[MANIFEST_KEY] = {
        "path": f"backend/data/processed/{OUTPUT_NAME}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "exceptions_sha256": hashlib.sha256(report_bytes).hexdigest(),
        "records": len(records),
        "exceptions": len(queue),
        "extractor_version": EXTRACTOR_VERSION,
        "source": {"sha256": inventory["source"]["sha256"]},
        "status": "extraction for review; not verified, not published",
    }
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
