"""The body of the approved PDF scanned for its structure, independently of the contents.

From PDF page 32 (the Preamble) to the end, each line is classified from its runs:

- a centred ``PART …`` line starts a Part; a centred ``CHAPTER …`` line starts a Chapter;
- an **Article heading** is a line whose first substantive run is **bold** and begins with an
  Article number and a stop (``21A.``). Leading superscript note markers (runs smaller than the
  line's body size) and a bracket are skipped only to find the number; nothing is removed from
  the text. The numbered entries of the Seventh Schedule's lists are not bold, so they are never
  taken for Articles;
- a centred ``… SCHEDULE`` or ``APPENDIX …`` line starts a Schedule or an Appendix.

The result is the sequence of structural starts with their PDF pages, reconciled against the
contents in ``scripts.constitution.inventory``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from scripts.part_iii.model import Line

FIRST_BODY_PAGE = 32
# ``243 ZI.`` and ``371-I.`` are printed with a space or hyphen inside the number (the hyphen
# keeps ``I`` from being read as a numeral); the identifier is the number without them.
_NUMBER = re.compile(r"^(\d{1,3}(?: *-?[A-Z]){0,3})\.\s")
_PART = re.compile(r"^\[?PART ([IVXLC]+[A-Z]?)(?![A-Za-z])")
# A Chapter heading is printed in small capitals, ``CHAPTER I.—THE EXECUTIVE``, and is not
# always centred (a long title starts near the margin); the dash after the number makes it
# distinctive, since the text refers to chapters in lower case.
_CHAPTER = re.compile(r"^\[?CHAPTER ([IVXLC]+)\.?\s*[—⎯―–-]")
_SCHEDULE = re.compile(
    r"^\[?(?:THE )?(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|"
    r"TWELFTH) SCHEDULE\b"
)
_APPENDIX = re.compile(r"^APPENDIX ([IVX]+)\b")
_OPENERS = re.compile(r"[*\[]+")  # ``[``, ``[[``, ``*[``: brackets and an asterisk note mark


@dataclass(frozen=True)
class Start:
    kind: str  # part | chapter | article | schedule | appendix | preamble
    ident: str
    page: int
    line: int  # index of the line on its page
    text: str  # the heading line as printed (plain)


def article_number(line: Line) -> str | None:
    """The Article number a heading line starts with, skipping leading note markers."""
    runs = list(line.runs)
    body = line.dominant_size or 9.0
    i = 0
    while i < len(runs) and (
        not runs[i].text.strip()
        or runs[i].size < 0.8 * body
        or _OPENERS.fullmatch(runs[i].text.strip()) is not None
    ):
        i += 1
    if i >= len(runs) or not runs[i].bold:
        return None
    text = "".join(r.text for r in runs[i:]).lstrip("*[ ")
    m = _NUMBER.match(text)
    return re.sub(r"[ -]", "", m.group(1)) if m else None


def _classify(
    line: Line, text: str, *, in_schedules: bool, in_appendices: bool
) -> tuple[str, str] | None:
    """The structural start a body line prints, if any, as ``(kind, ident)``."""
    centred = line.x0 >= 90
    # an Appendix reprints an amending Act with its own Schedules; those are not the
    # Constitution's
    if (centred or line.x0 >= 60) and not in_appendices and len(text) < 40:
        m = _SCHEDULE.match(text)
        if m:
            return "schedule", m.group(1).title() + " Schedule"
    m = _APPENDIX.match(text) if centred else None
    if m:
        return "appendix", f"Appendix {m.group(1)}"
    if in_schedules:
        return None  # Schedules number their own paragraphs; those are not Articles
    m = _PART.match(text) if centred else None
    if m:
        return "part", f"Part {m.group(1)}"
    m = _CHAPTER.match(text)
    if m:
        return "chapter", m.group(1)
    number = article_number(line) if line.x0 < 90 else None
    return ("article", number) if number is not None else None


def scan(page_lines: Mapping[int, Sequence[Line]]) -> list[Start]:
    starts: list[Start] = []
    in_schedules = in_appendices = False
    for page in sorted(page_lines):
        for index, line in enumerate(page_lines[page]):
            text = line.plain.strip()
            if page == FIRST_BODY_PAGE and text == "PREAMBLE":
                starts.append(Start("preamble", "Preamble", page, index, text))
                continue
            found = text and _classify(
                line, text, in_schedules=in_schedules, in_appendices=in_appendices
            )
            if found:
                starts.append(Start(found[0], found[1], page, index, text))
                in_schedules = in_schedules or found[0] in ("schedule", "appendix")
                in_appendices = in_appendices or found[0] == "appendix"
    return starts
