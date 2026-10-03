"""The Part III entries of the printed table of contents (ADR 0012, A2; H7).

The contents set each entry as a number column (left of ``TITLE_COLUMN_X``)
and a title column, with centred sub-headings between entries. An omitted
Article's entry is bracketed and says so: ``[31. Compulsory acquisition of
property —Omitted.]``. A2 takes the three omitted Articles' titles from here,
as printed, without the brackets; for the others, the body heading is the
title and the contents only cross-check it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from scripts.part_iii.model import Line, collapse
from scripts.part_iii.pages import HEADING_MIN_X, ExtractionError

TITLE_COLUMN_X = 70.0
_ENTRY = re.compile(r"^(\[?)(\d{1,3}[A-Z]{0,2})\.\s*(.*)$")


def toc_titles(lines: Sequence[Line], numbers: Sequence[str]) -> dict[str, str]:
    """Each wanted number's contents title, as printed, brackets removed."""
    entries: dict[str, list[str]] = {}
    bracketed: set[str] = set()
    current: str | None = None
    for line in lines:
        match = _ENTRY.match(line.plain) if line.x0 < TITLE_COLUMN_X else None
        if match is not None:
            current = match.group(2)
            entries[current] = [match.group(3)]
            if match.group(1):
                bracketed.add(current)
        elif line.x0 >= HEADING_MIN_X:
            current = None  # a centred sub-heading ends the entry
        elif current is not None:
            entries[current].append(line.plain)
    titles: dict[str, str] = {}
    for number in numbers:
        if number not in entries:
            raise ExtractionError(f"the contents have no entry for Article {number}")
        title = collapse(" ".join(entries[number]))
        if number in bracketed:
            title = title.removesuffix("]").rstrip()
        titles[number] = title
    return titles
