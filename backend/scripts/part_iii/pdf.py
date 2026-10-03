"""Reading the approved PDF into ``Line`` objects — pdfminer.six (§8.2, REQ-ING-008).

The only module that touches pdfminer or the file. It refuses any file whose
SHA-256 is not the approved one (ADR 0012, A1) before reading a byte of
layout, and turns each printed line into font runs: characters of one font
and size, with pdfminer's inserted spaces kept as text.

A printed line can come out as several horizontal segments (justified text);
segments on one baseline, within ``BASELINE_TOLERANCE`` points, are merged
left to right with a space between them. The baseline of a line is the median
bottom edge of its dominant-size characters, so a superscript marker (which
sits lower or higher in the font box) never moves it.
"""

from __future__ import annotations

import hashlib
import statistics
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTAnno, LTChar, LTComponent, LTTextContainer, LTTextLine

from scripts.part_iii.model import Line, Run
from scripts.part_iii.source import EXPECTED_SHA256

__all__ = ["EXPECTED_SHA256", "SourceMismatchError", "read_lines", "verify_source"]
#: pdfminer's layout analysis, fixed so every run sees the same lines.
LAPARAMS: dict[str, float] = {
    "line_overlap": 0.5,
    "char_margin": 2.0,
    "line_margin": 0.5,
    "word_margin": 0.1,
    "boxes_flow": 0.5,
}
BASELINE_TOLERANCE = 1.5


class SourceMismatchError(Exception):
    """The file is not the approved source PDF."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_source(path: Path) -> str:
    """The file's SHA-256 if it is the approved PDF; ``SourceMismatchError`` otherwise."""
    actual = file_sha256(path)
    if actual != EXPECTED_SHA256:
        raise SourceMismatchError(f"SHA-256 {actual} is not the approved {EXPECTED_SHA256}")
    return actual


def read_lines(path: Path, pdf_pages: Sequence[int]) -> dict[int, list[Line]]:
    """Every printed line of ``pdf_pages`` (1-based), top to bottom, per page."""
    params = LAParams(
        line_overlap=LAPARAMS["line_overlap"],
        char_margin=LAPARAMS["char_margin"],
        line_margin=LAPARAMS["line_margin"],
        word_margin=LAPARAMS["word_margin"],
        boxes_flow=LAPARAMS["boxes_flow"],
    )
    layouts = extract_pages(path, page_numbers=[page - 1 for page in pdf_pages], laparams=params)
    lines: dict[int, list[Line]] = {}
    for page, layout in zip(pdf_pages, layouts, strict=True):
        segments = [_segment(page, line) for line in _text_lines(layout)]
        lines[page] = merge_segments([segment for segment in segments if segment is not None])
    return lines


def merge_segments(segments: Iterable[Line]) -> list[Line]:
    """Segments on one baseline become one line, left to right; lines top to bottom."""
    groups: list[list[Line]] = []
    for segment in sorted(segments, key=lambda line: (-line.base, line.x0)):
        if groups and abs(groups[-1][0].base - segment.base) <= BASELINE_TOLERANCE:
            groups[-1].append(segment)
        else:
            groups.append([segment])
    merged: list[Line] = []
    for group in groups:
        ordered = sorted(group, key=lambda line: line.x0)
        runs: list[Run] = []
        for segment in ordered:
            runs += [Run(" ", 0.0), *segment.runs] if runs else list(segment.runs)
        merged.append(Line(ordered[0].page, ordered[0].x0, group[0].base, tuple(runs)))
    return merged


def _text_lines(container: Iterable[LTComponent]) -> Iterator[LTTextLine]:
    for element in container:
        if isinstance(element, LTTextLine):
            yield element
        elif isinstance(element, LTTextContainer):
            yield from _text_lines(element)


def _style(char: LTChar) -> tuple[float, bool, bool, bool]:
    name = char.fontname.split("+")[-1]
    italic = "Italic" in name or "Oblique" in name
    return round(char.size, 1), "Bold" in name, italic, "Symbol" in name


def _segment(page: int, line: LTTextLine) -> Line | None:
    """One pdfminer line as runs, or None if it holds no visible character."""
    runs: list[Run] = []
    bottoms: dict[float, list[float]] = {}
    for item in line:
        if isinstance(item, LTChar):
            size, bold, italic, symbol = _style(item)
            if item.get_text().strip():
                bottoms.setdefault(size, []).append(item.y0)
            if runs and (runs[-1].size, runs[-1].bold, runs[-1].italic, runs[-1].symbol) == (
                size,
                bold,
                italic,
                symbol,
            ):
                runs[-1] = Run(runs[-1].text + item.get_text(), size, bold, italic, symbol)
            else:
                runs.append(Run(item.get_text(), size, bold, italic, symbol))
        elif isinstance(item, LTAnno) and runs:
            last = runs[-1]
            runs[-1] = Run(
                last.text + item.get_text(), last.size, last.bold, last.italic, last.symbol
            )
    if not bottoms:
        return None
    dominant = Line(page, line.x0, 0.0, tuple(runs)).dominant_size
    base = statistics.median(bottoms.get(dominant) or next(iter(bottoms.values())))
    return Line(page, line.x0, base, tuple(runs))
