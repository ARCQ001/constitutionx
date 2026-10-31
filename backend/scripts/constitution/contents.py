"""The printed table of contents of the approved PDF, parsed into an ordered inventory.

PDF pages 4–31 list, in order: the Preamble; each Part (``PART I`` … ``PART XXII``, with
suffixed Parts such as ``IVA``, ``IXA``, ``IXB``, ``XIVA``) and its title; Chapters where the
Constitution has them; the centred sub-headings that group Articles; every Article (an omitted
one bracketed and marked ``—Omitted.``); then the Schedules with their internal parts, and the
Appendices. Lines are read with the pipeline's own reader (``scripts.part_iii.pdf``); their
positions classify them:

- a line starting at ``x0 < 70`` with ``N.`` or ``[N.`` is an Article entry; lines further
  right until the next entry continue its title;
- a centred line (``x0 ≥ 100``) is a Part, Chapter or sub-heading line;
- after ``SCHEDULES``, a left-margin line naming a Schedule starts one, an indented line
  naming a part (``PART A—``, ``I. —``, ``List I —``) starts a Schedule part.

Nothing here decides what a provision says; it records what the contents list, in order, for
reconciliation with the body (``scripts.constitution.inventory``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from scripts.part_iii.model import Line, collapse

CONTENTS_PAGES = tuple(range(4, 32))
_CENTRED = 92.0  # an entry's continuation lines start at x0 ≤ 87; sub-headings from 96
_ENTRY_X = 70.0
# ``243-I.``/``243-O.``: the contents hyphenate a suffix that could be read as a numeral;
# ``371B .``: a stray space before the stop. Both name the Article the body prints as ``243I.``.
_ENTRY = re.compile(r"^(\[?)(\d{1,3}(?:-?[A-Z]){0,3}) ?\.\s*(.*)$")
_PART = re.compile(r"^\[?PART ([IVXLC]+[A-Z]?)(?![A-Za-z])\.?\s*[—⎯―–-]*\s*(.*?)\]?$")
_CHAPTER = re.compile(r"^\[?CHAPTER ([IVXLC]+)\.?\s*[—⎯―–-]*\s*(.*?)\]?$")
_SCHEDULE = re.compile(
    r"^(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH)"
    r" SCHEDULE\s*[—⎯—-]?\s*(.*)$"
)
_SCHEDULE_PART = re.compile(r"^(PART [A-Z]|List [IVX]+|[IVX]+\.)\s*[—⎯—-]?\s*(.*)$")
_APPENDIX = re.compile(r"^APPENDIX ([IVX]+)\.?\s*[—⎯—-]*\s*(.*)$")
_OMITTED = re.compile(r"[—⎯—-]?\s*\[?Omitted\.?\]?\s*$")  # ``306 …⎯Omitted`` has no stop
_TRAILING = re.compile(r"[\s.—⎯—\-\]]+$")


@dataclass
class Entry:
    kind: str  # preamble|part|chapter|subheading|article|schedule|schedule_part|appendix
    ident: str
    title: str
    toc_page: int
    omitted: bool = False
    part: str | None = None
    chapter: str | None = None
    lines: list[str] = field(default_factory=list)
    printed: str = ""  # the entry's text as printed, before ``—Omitted.`` is separated

    def finish(self) -> None:
        text = collapse(_join(self.lines))
        self.printed = text.removesuffix("]").rstrip()
        if self.kind == "article":
            text = text.removesuffix("]").rstrip()
            if _OMITTED.search(text):
                self.omitted = True
                text = _TRAILING.sub("", _OMITTED.sub("", text))
                if text:
                    text += "."  # the title as printed ends with its stop
                # else ``[238. Omitted.]``: the contents print no title
        elif self.kind == "schedule_part" and _OMITTED.fullmatch(text):
            self.omitted = True  # ``PART B.—[Omitted.]``
            text = ""
        elif self.kind in ("part", "chapter"):
            if _OMITTED.search(text):
                self.omitted = True
                text = _TRAILING.sub("", _OMITTED.sub("", text))
            if text.startswith("Omitted "):
                self.omitted = True  # ``[PART VII.—Omitted] THE STATES IN PART B …``
                text = text.removeprefix("Omitted ")
        self.title = text.strip()
        if self.kind == "subheading":
            self.ident = f"{self.part or ''}/{self.chapter or ''}/{self.title}"


def _join(lines: Sequence[str]) -> str:
    """Lines of one title; a line ending in a hyphen (``AUDITOR-``) runs on without a space."""
    out = ""
    for line in lines:
        line = line.strip()
        out += line if not out or out.endswith("-") else " " + line
    return out


def _is_upper(text: str) -> bool:
    return text.upper() == text and any(c.isalpha() for c in text)


class _Parser:
    """The contents, line by line: what is open decides where a continuation line goes."""

    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.current: Entry | None = None  # the entry taking continuation lines
        self.heading: Entry | None = None  # a Part, Chapter or sub-heading still taking lines
        self.part: str | None = None
        self.chapter: str | None = None
        self.schedule: str | None = None
        self.in_schedules = False

    def _open(self, entry: Entry, *, heading: bool = False) -> None:
        self.entries.append(entry)
        if heading:
            self.current, self.heading = None, entry
        else:
            self.current = entry
            self.heading = None

    def feed(self, page: int, line: Line) -> None:
        text = line.plain.strip()
        if not text or line.dominant_size > 9.5 or text == "ARTICLES":  # title and "CONTENTS"
            return
        if text == "PREAMBLE" and not self.entries:
            self._open(Entry("preamble", "Preamble", "Preamble", page))
            self.current = None
        elif text in ("SCHEDULES", "APPENDICES"):
            self.current = self.heading = None
            self.in_schedules, self.part, self.chapter = True, None, None
        elif self.in_schedules:
            self._schedules(page, line, text)
        elif not self._part_or_chapter(page, text):
            self._article_or_subheading(page, line, text)

    def _schedules(self, page: int, line: Line, text: str) -> None:
        appendix, schedule = _APPENDIX.match(text), _SCHEDULE.match(text)
        if (appendix or schedule) and line.x0 < 45:
            if appendix:
                self._open(Entry("appendix", f"Appendix {appendix.group(1)}", "", page,
                                 lines=[appendix.group(2)]))  # fmt: skip
            elif schedule:
                self.schedule = schedule.group(1).title() + " Schedule"
                self._open(Entry("schedule", self.schedule, "", page, lines=[schedule.group(2)]))
            return
        part = _SCHEDULE_PART.match(text)
        if part and 55 <= line.x0 < 75 and self.schedule is not None:
            label = part.group(1).rstrip(".")
            self._open(Entry("schedule_part", f"{self.schedule}, {label}", "", page,
                             part=self.schedule, lines=[part.group(2)]))  # fmt: skip
        elif self.current is not None:
            self.current.lines.append(text)

    def _part_or_chapter(self, page: int, text: str) -> bool:
        omitted = text.startswith("[")  # a bracketed Part or Chapter is an omitted one
        m = _PART.match(text)
        if m:  # distinctive at any position
            self.part, self.chapter = m.group(1), None
            self._open(Entry("part", f"Part {self.part}", "", page, part=self.part,
                             omitted=omitted, lines=[m.group(2)] if m.group(2) else []),
                       heading=True)  # fmt: skip
            return True
        m = _CHAPTER.match(text)
        if m and self.part is not None:
            self.chapter = m.group(1)
            self._open(Entry("chapter", f"Part {self.part}, Chapter {self.chapter}", "", page,
                             part=self.part, chapter=self.chapter, omitted=omitted,
                             lines=[m.group(2)] if m.group(2) else []), heading=True)  # fmt: skip
            return True
        return False

    def _article_or_subheading(self, page: int, line: Line, text: str) -> None:
        entry = _ENTRY.match(text) if line.x0 < _ENTRY_X else None
        upper = _is_upper(text)
        open_heading = self.heading.kind if self.heading is not None else None
        if open_heading in ("part", "chapter") and upper and entry is None:
            assert self.heading is not None
            self.heading.lines.append(text)  # a Part or Chapter title, or its next line
        elif line.x0 >= _CENTRED:
            if open_heading == "subheading" and not upper:
                assert self.heading is not None
                self.heading.lines.append(text)  # a sub-heading printed on two lines
                return
            self._open(Entry("subheading", "", "", page, part=self.part, chapter=self.chapter,
                             lines=[text]), heading=True)  # fmt: skip
        elif entry is not None:
            self._open(Entry("article", entry.group(2).replace("-", ""), "", page,
                             part=self.part, chapter=self.chapter,
                             lines=[entry.group(3)]))  # fmt: skip
        elif self.current is not None:
            self.current.lines.append(text)


def parse_contents(page_lines: Mapping[int, Sequence[Line]]) -> list[Entry]:
    parser = _Parser()
    for page in sorted(page_lines):
        for line in page_lines[page]:
            parser.feed(page, line)
    for entry in parser.entries:
        if entry.kind != "preamble":
            entry.finish()
    return parser.entries
