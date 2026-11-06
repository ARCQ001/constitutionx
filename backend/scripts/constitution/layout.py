"""Printed lines with the position of every character — for the structured layouts (ADR 0019).

``scripts.part_iii.pdf.read_lines`` joins the pdfminer lines on one baseline into one printed
line and keeps only its first left edge. A table row is printed across columns, and pdfminer
sometimes joins two columns into one segment ("Bhurungamari Dinhata"), so the structure
builder needs each character's own left edge. This reads the same pages with the same
parameters and the same grouping as ``read_lines``: ``PositionedLine.line`` is exactly the
``read_lines`` line, and ``chars`` are its characters left to right with their x positions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTChar, LTTextLine

from scripts.part_iii.model import Line, Run
from scripts.part_iii.pdf import BASELINE_TOLERANCE, LAPARAMS, _segment, _text_lines


@dataclass(frozen=True)
class PositionedChar:
    text: str
    x0: float
    x1: float
    size: float


@dataclass(frozen=True)
class PositionedLine:
    line: Line
    chars: tuple[PositionedChar, ...]


def _chars(line: LTTextLine) -> list[PositionedChar]:
    return [
        PositionedChar(item.get_text(), item.x0, item.x1, round(item.size, 1))
        for item in line
        if isinstance(item, LTChar)
    ]


def read_positioned(path: Path, pdf_pages: Sequence[int]) -> dict[int, list[PositionedLine]]:
    params = LAParams(
        line_overlap=LAPARAMS["line_overlap"],
        char_margin=LAPARAMS["char_margin"],
        line_margin=LAPARAMS["line_margin"],
        word_margin=LAPARAMS["word_margin"],
        boxes_flow=LAPARAMS["boxes_flow"],
    )  # the same parameters as ``scripts.part_iii.pdf.read_lines``
    layouts = extract_pages(path, page_numbers=[page - 1 for page in pdf_pages], laparams=params)
    result: dict[int, list[PositionedLine]] = {}
    for page, layout in zip(pdf_pages, layouts, strict=True):
        found = []
        for text_line in _text_lines(layout):
            segment = _segment(page, text_line)
            if segment is not None:
                found.append((segment, _chars(text_line)))
        found.sort(key=lambda pair: (-pair[0].base, pair[0].x0))
        groups: list[list[tuple[Line, list[PositionedChar]]]] = []
        for pair in found:
            if groups and abs(groups[-1][0][0].base - pair[0].base) <= BASELINE_TOLERANCE:
                groups[-1].append(pair)
            else:
                groups.append([pair])
        lines: list[PositionedLine] = []
        for group in groups:
            ordered = sorted(group, key=lambda pair: pair[0].x0)
            runs: list[Run] = []
            chars: list[PositionedChar] = []
            for segment, segment_chars in ordered:
                runs += [Run(" ", 0.0), *segment.runs] if runs else list(segment.runs)
                chars += segment_chars
            first = ordered[0][0]
            lines.append(PositionedLine(Line(page, first.x0, group[0][0].base, tuple(runs)),
                                        tuple(chars)))  # fmt: skip
        result[page] = lines
    return result
