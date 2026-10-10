"""The span-level page model the extractor works on (ADR 0012, A4; REQ-ING-008).

A ``Run`` is a stretch of one line printed in one font at one size; a ``Line``
is one printed line, its horizontal segments already merged. Everything after
the PDF reader works on these, so the rules can be tested on synthetic pages
without the PDF, which is never committed (REQ-GIT-015).

Font facts the source uses (ADR 0012, H1–H3):

- body text is about 9 pt; notes at the foot of a page are 7–8 pt;
- a footnote or amendment marker is a superscript of about 6 pt (or 4.6 pt for
  a note label), never part of the text it precedes;
- a pending-amendment marker is a Symbol-font asterisk, U+F02A.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

#: The Symbol-font asterisk the source prints as a pending-amendment marker (H3).
SYMBOL_STAR = ""
#: At or below this size a run is a superscript marker, never text (H1).
MARKER_MAX_SIZE = 6.5
#: Below this dominant size a line belongs to the notes at the foot of the page.
NOTE_MAX_SIZE = 8.5

_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class Run:
    """One stretch of a line in a single font and size."""

    text: str
    size: float
    bold: bool = False
    italic: bool = False
    symbol: bool = False

    @property
    def is_marker(self) -> bool:
        """A superscript footnote or amendment marker (H1, H3)."""
        core = self.text.strip()
        if not core or self.size > MARKER_MAX_SIZE:
            return False
        return core.isdigit() or set(core) == {SYMBOL_STAR}

    @property
    def label(self) -> str:
        """A marker's label: its digits, or one ``*`` per Symbol asterisk."""
        return self.text.strip().replace(SYMBOL_STAR, "*")


@dataclass(frozen=True, slots=True)
class Line:
    """One printed line: its page, left edge, baseline and runs, left to right."""

    page: int
    x0: float
    base: float
    runs: tuple[Run, ...]

    @property
    def plain(self) -> str:
        """The line's text without markers, whitespace collapsed."""
        text = "".join(run.text for run in self.runs if not run.is_marker)
        return _WHITESPACE.sub(" ", text).strip()

    @property
    def dominant_size(self) -> float:
        """The size most of the line's visible characters are printed in."""
        sizes: Counter[float] = Counter()
        for run in self.runs:
            sizes[run.size] += sum(1 for char in run.text if not char.isspace())
        if not sizes:
            return 0.0
        return max(sizes.items(), key=lambda item: (item[1], item[0]))[0]

    @property
    def markers(self) -> tuple[str, ...]:
        return tuple(run.label for run in self.runs if run.is_marker)


def collapse(text: str) -> str:
    """Whitespace runs to one space — the PDF's justification spacing, not text."""
    return _WHITESPACE.sub(" ", text).strip()
