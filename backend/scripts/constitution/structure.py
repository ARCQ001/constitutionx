"""Structured reading layouts for the units the paragraph rules cannot show (ADR 0019).

Eleven units print alternatives stacked, columns, or leader-dot rows: the oath forms in
Articles 60, 69 and 159 and the Third Schedule; the salary rows of the Second Schedule (Parts A
and D); the tables of the First Schedule (Parts I and II) and the Fourth Schedule; the list of
the Eighth Schedule; and the Act in Appendix I, with its enclave tables and signature blocks.

The official text is never changed. Each unit gets a ``Structure`` beside it: headings,
paragraphs (a stacked choice becomes one ``ChoiceSegment``) and tables (cells by column, with
the page each row starts on and the column header a page repeats). It is built
deterministically from the extracted lines and, for the column layouts, the x position of
every printed character (``scripts.constitution.layout``), with the per-unit rules below.
The build refuses unless the structure's words are exactly the official text's words (leader
dots aside), so nothing is added, dropped or altered; the only rearrangements are reading
order within a table (cells by column) and the ``RELOCATIONS`` listed with their evidence.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.schemas.jsonb.constitution import Structure
from scripts.constitution.layout import PositionedChar, PositionedLine, read_positioned
from scripts.part_iii.model import Line

MARKER = re.compile(r"\[\^\d+\]")
LEADER = re.compile(r"^(?:\.{2,}|…+)$")
TRAILING_LEADER = re.compile(r"(?<=\w)(?:\.{3,}|…{2,})$")
LABEL = re.compile(r"^\[*\d+[A-Z]?\.\]*$")  # "1.", "[2.", "[10.]" (markers already removed)
SUB_ROW = re.compile(r"^\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\)$")
STACKED = "solemnly affirm"
SWEAR = "swear in the name of God"


class StructureError(Exception):
    pass


# --- words ---------------------------------------------------------------------------------


def words(text: str) -> Counter[str]:
    """The text's words, lower-cased: markers, italics marks, hyphens and leader dots aside."""
    plain = MARKER.sub(" ", text).replace("_", " ").replace("-", " ")
    return Counter(word.lower() for word in re.findall(r"[^\W_]+", plain))


def structure_words(structure: Mapping[str, Any]) -> Counter[str]:
    found: Counter[str] = Counter()
    for block in structure["blocks"]:
        if block["type"] == "heading":
            found += words(block["text"])
        elif block["type"] == "paragraph":
            for segment in block["segments"]:
                for text in segment.get("choices") or [segment.get("text", "")]:
                    found += words(text)
        else:
            for column in block["columns"]:
                found += words(column)
            for row in block["rows"]:
                for cell in row["cells"]:
                    found += words(cell)
                found += words(row["repeated_header"] or "")
    return found


def _norm(text: str) -> str:
    return "".join(c.lower() for c in MARKER.sub("", text) if c.isalnum())


# --- paragraph units: oaths and leader rows ---------------------------------------------


def _paragraph(text: str, indent: int = 0) -> dict[str, Any]:
    return {"type": "paragraph", "segments": [{"text": text}], "indent": indent}


def _oath(before: str, after: str) -> dict[str, Any]:
    """The paragraph holding "swear in the name of God", the stacked "solemnly affirm" printed
    under it, and the paragraph the printed line continues in, as one sentence with a choice."""
    head, _, tail = before.partition(SWEAR)
    rest = " ".join(part for part in (tail.strip(), after.strip()) if part)
    return {
        "type": "paragraph",
        "segments": [{"text": head.rstrip()}, {"choices": [SWEAR, STACKED]}, {"text": rest}],
        "indent": 0,
    }


def paragraph_blocks(
    paragraphs: Sequence[str], indents: Sequence[int] | None
) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    levels = list(indents) if indents and len(indents) == len(paragraphs) else []
    i = 0
    while i < len(paragraphs):
        text = paragraphs[i]
        stacked = i + 2 < len(paragraphs) and paragraphs[i + 1].strip() == STACKED
        if stacked and text.count(SWEAR) == 1:
            blocks.append(_oath(text, paragraphs[i + 2]))
            i += 3
            continue
        if is_heading(text):
            blocks.append({"type": "heading", "text": text})
        else:
            blocks.append(_paragraph(text, levels[i] if levels else 0))
        i += 1
    return blocks


@dataclass(frozen=True)
class LeaderRows:
    """Leader-dot rows printed as one paragraph: the exact paragraph and its rows."""

    paragraph: str
    rows: tuple[tuple[str, str], ...]


#: Rows separated by leader dots, by unit. The paragraph must be printed exactly so.
LEADER_ROWS: dict[str, tuple[LeaderRows, ...]] = {
    "schedule_part:second/PART_A": (
        LeaderRows("The President …… 10,000 rupees[^2].",
                   (("The President", "10,000 rupees[^2]."),)),
        LeaderRows("The Governor of a State …… 5,500 rupees[^3].",
                   (("The Governor of a State", "5,500 rupees[^3]."),)),
    ),
    "schedule_part:second/PART_D": (
        LeaderRows(
            "The Chief Justice .. [^2][10,000 rupees.].[^3] Any other Judge .. "
            "[^4][9,000 rupees.].[^5]",
            (("The Chief Justice", "[^2][10,000 rupees.].[^3]"),
             ("Any other Judge", "[^4][9,000 rupees.].[^5]")),
        ),
        LeaderRows("The Chief Justice .. [^8][9,000 rupees][^9]",
                   (("The Chief Justice", "[^8][9,000 rupees][^9]"),)),
        LeaderRows("Any other Judge .. [^10][8,000 rupees]:[^11]",
                   (("Any other Judge", "[^10][8,000 rupees]:[^11]"),)),
    ),
}  # fmt: skip

#: Words placed with the row they belong to rather than where the page prints them.
RELOCATIONS: dict[str, tuple[str, ...]] = {
    "appendix:I": (
        'Table A (PDF 390): the header prints "No." on its second line under "Name of Chhits" '
        '(x 66); it is the second line of "Sl. No.", as Table B prints it in the first column '
        "(PDF 396, x 36).",
    ),
    "schedule_part:second/PART_D": (
        'Paragraph 9(1): PDF 296 prints "Any" at the end of the Chief Justice row (after "10,000 '
        'rupees.].*"), and "other Judge" on the next line; "Any other Judge" is the second row, '
        "as paragraph 10(1) prints it on PDF 297.",
    ),
}


def _leader_table(spec: LeaderRows, page: int) -> dict[str, Any]:
    rows = [{"kind": "row", "cells": list(cells), "pdf_page": page, "repeated_header": None}
            for cells in spec.rows]  # fmt: skip
    return {"type": "table", "columns": [], "rows": rows}


def leader_blocks(key: str, blocks: list[dict[str, Any]], page: int) -> list[dict[str, Any]]:
    specs = {spec.paragraph: spec for spec in LEADER_ROWS.get(key, ())}
    out, used = [], set()
    for block in blocks:
        text = block["segments"][0].get("text") if block["type"] == "paragraph" else None
        if text in specs and len(block["segments"]) == 1:
            out.append(_leader_table(specs[text], page))
            used.add(text)
        else:
            out.append(block)
    if used != set(specs):
        raise StructureError(f"{key}: leader rows not found: {sorted(set(specs) - used)}")
    return out


# --- column units ------------------------------------------------------------------------


@dataclass(frozen=True)
class TableSpec:
    """A table in a ``lines`` unit, from the line whose normalised text starts with ``first``
    to the one that starts with ``last`` (both included)."""

    first: str
    last: str
    columns_x: tuple[float, ...]  # left edges of columns 2..n (column 1 starts at 0)
    header_lines: int = 0
    numbering: str | None = None  # the column-number row ("123456"), repeated on each page
    repeated_headers: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()  # normalised text of caption lines across the table
    total: re.Pattern[str] | None = None
    # Parallel blocks (signatures): one row, each cell its column's lines, line breaks kept.
    one_row: bool = False
    # First Schedule (two columns, Name and Territories/Extent). A row's first line splits
    # where its entry begins ("The territory" / "The territories": every entry so begins),
    # because that word is sometimes printed left of the column after no more than a word
    # space (PDF 287 "[Odisha] The", 3.2 pt). Continuation lines split at their first column
    # gap inside ``gap_split`` (Part I's column is at x 107, Part II's at 118-121).
    gap_split: tuple[float, float] | None = None
    # (word, printed column, column it belongs to) for header words printed out of place
    header_moves: tuple[tuple[str, int, int], ...] = ()


#: Units printed as a list, one entry per line: each line is its own block (the paragraph
#: rule would join entries 18-22, which continue on PDF 357 with no gap).
LINE_LISTS = frozenset({"schedule:eighth"})

TABLES: dict[str, tuple[TableSpec, ...]] = {
    "schedule_part:first/I": (
        TableSpec("nameterritories", "\x00end", (100.0,), header_lines=1,
                  repeated_headers=("nameterritories",), gap_split=(95.0, 130.0)),
    ),
    "schedule_part:first/II": (
        TableSpec("nameextent", "\x00end", (100.0,), header_lines=1,
                  repeated_headers=("nameterritories",), gap_split=(95.0, 130.0)),
    ),
    "schedule:fourth": (
        TableSpec("1andhrapradesh", "\x00end", (100.0, 280.0), total=re.compile(r"^Total\b")),
    ),
    "appendix:I": (
        TableSpec("slnameofchhitschhitno", "1716063", (62.0, 135.0, 184.0, 238.0, 300.0),
                  header_lines=3, numbering="123456", header_moves=(("No.", 1, 0),),
                  groups=("aenclaveswithindependentchhits", "enclaveswithfragmentedchhits"),
                  total=re.compile(r"^[\d,.]+$")),
        TableSpec("brigjrpeter", "indiacalcutta", (195.0,), one_row=True),
        TableSpec("slnameofchhitslyingwithin", "totalarea", (62.0, 150.0, 210.0, 278.0, 300.0),
                  header_lines=3, numbering="123456",
                  groups=("aenclaveswithindependentchhits", "benclaveswithfragmentedchhits"),
                  total=re.compile(r"^Total Area")),
        TableSpec("brigjrpeter", "indiacalcutta", (195.0,), one_row=True),
    ),
}  # fmt: skip


@dataclass
class Token:
    text: str
    x0: float


def _marker_flags(line: Line, chars: Sequence[PositionedChar]) -> list[bool]:
    """For each character: is it part of a superscript marker run (``Run.is_marker``)?"""
    flags, i = [], 0
    for run in line.runs:
        if run.size == 0.0:  # the space put between joined segments
            continue
        for c in run.text:
            if i < len(chars) and chars[i].text == c:
                flags.append(run.is_marker)
                i += 1
    if i != len(chars):
        raise StructureError(f"PDF {line.page}: characters and runs do not align")
    return flags


def tokens(text: str, positioned: PositionedLine) -> list[Token]:
    """The extracted line's words with the x position of their first printed character."""
    flags = _marker_flags(positioned.line, positioned.chars)
    printed = [(c.text.lower(), c.x0) for c, marker in zip(positioned.chars, flags, strict=True)
               if c.text.isalnum() and not marker]  # fmt: skip
    if "".join(c for c, _ in printed) != _norm(text):
        raise StructureError(f"PDF {positioned.line.page}: '{text[:50]}' does not match the page")
    found: list[Token] = []
    pending: list[str] = []
    at = 0
    for word in text.split(" "):
        size = len(_norm(word))
        if not size:
            pending.append(word)
            continue
        x0 = printed[at][1]
        found += [Token(p, x0) for p in pending] + [Token(word, x0)]
        pending, at = [], at + size
    last = found[-1].x0 if found else positioned.line.x0
    return found + [Token(p, last) for p in pending]


def align(lines: Sequence[str], positioned: Sequence[PositionedLine]) -> list[PositionedLine]:
    """The printed line of each extracted line, in order (notes and running heads skipped)."""
    found, j = [], 0
    for text in lines:
        want = _norm(text)
        while j < len(positioned) and _norm(positioned[j].line.plain) != want:
            j += 1
        if j == len(positioned):
            raise StructureError(f"no printed line for '{text[:60]}'")
        found.append(positioned[j])
        j += 1
    return found


def _column(x0: float, columns_x: Sequence[float]) -> int:
    return sum(1 for edge in columns_x if x0 >= edge)


COLUMN_GAP = 6.0  # word spaces are about 3 pt; the gap between two columns is wider


def gap_edge(chars: Sequence[PositionedChar], low: float, high: float) -> float:
    """The x where a two-column line's second column starts: its first gap of at least
    ``COLUMN_GAP`` landing between ``low`` and ``high``; ``low`` if it starts there already;
    beyond the line if it has no second column."""
    printed = [c for c in chars if c.text.strip()]
    if not printed or printed[0].x0 >= low:
        return low
    for before, char in zip(printed, printed[1:], strict=False):
        if char.x0 - before.x1 >= COLUMN_GAP and low <= char.x0 <= high:
            return char.x0
    return float("inf")


def _entry_edge(found: Sequence[Token]) -> float | None:
    """Where a First Schedule row's entry begins on its first line: at "The territor…"."""
    plain = [MARKER.sub("", t.text).lstrip("[") for t in found]
    if not plain or not LABEL.match(plain[0]):
        return None
    for i in range(1, len(found) - 1):
        if plain[i] == "The" and plain[i + 1].startswith("territor"):
            return found[i].x0
    return None


def _cells(found: Sequence[Token], width: int, columns_x: Sequence[float]) -> list[list[str]]:
    cells: list[list[str]] = [[] for _ in range(width)]
    for token in found:
        text = TRAILING_LEADER.sub("", token.text)  # "Kashmir......" (PDF 306): dots are layout
        if text and not LEADER.match(text):
            cells[_column(token.x0, columns_x)].append(text)
    return cells


@dataclass
class _Table:
    spec: TableSpec
    columns: list[list[str]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    open_row: list[list[str]] | None = None
    pending_header: str | None = None

    def close(self) -> None:
        if self.open_row is not None:
            self.rows[-1]["cells"] = [" ".join(cell) for cell in self.open_row]
            self.open_row = None

    def start(self, kind: str, cells: list[list[str]], page: int) -> None:
        self.close()
        self.rows.append({"kind": kind, "cells": [], "pdf_page": page,
                          "repeated_header": self.pending_header})  # fmt: skip
        self.pending_header = None
        self.open_row = cells

    def add(
        self, text: str, found: list[Token], page: int, chars: Sequence[PositionedChar]
    ) -> None:
        spec, width = self.spec, len(self.spec.columns_x) + 1
        columns_x = spec.columns_x
        if spec.gap_split is not None:
            columns_x = (_entry_edge(found) or gap_edge(chars, *spec.gap_split),)
        norm = _norm(text)
        if len(self.columns) < spec.header_lines:
            self.columns.append([" ".join(c) for c in _cells(found, width, columns_x)])
            return
        if norm in (spec.numbering, *spec.repeated_headers):
            self.pending_header = text.replace("_", "")
            return
        cells = _cells(found, width, columns_x)
        if spec.one_row:
            self._add_to_single_row(cells, page)
        else:
            self._add_row_line(text, norm, cells, page)

    def _add_to_single_row(self, cells: list[list[str]], page: int) -> None:
        if not self.rows:
            self.rows.append({"kind": "row", "cells": [""] * len(cells), "pdf_page": page,
                              "repeated_header": None})  # fmt: skip
        row = self.rows[0]["cells"]
        for column, words_ in enumerate(cells):
            if words_:
                row[column] = "\n".join(filter(None, (row[column], " ".join(words_))))

    def _add_row_line(self, text: str, norm: str, cells: list[list[str]], page: int) -> None:
        spec = self.spec
        if not norm:  # a row of asterisks: an entry printed as omitted
            self.start("group", [[text]], page)
        elif norm in spec.groups:
            self.start("group", [[" ".join(sum(cells, []))]], page)
        elif spec.total is not None and spec.total.match(MARKER.sub("", text)):
            self.start("total", cells, page)
        elif self._starts_row(cells):
            self.start("row", cells, page)
        elif self.open_row is None:
            raise StructureError(f"'{text[:50]}' continues no row")
        else:
            for column, words_ in enumerate(cells):
                self.open_row[column] += words_

    @staticmethod
    def _starts_row(cells: list[list[str]]) -> bool:
        first = [MARKER.sub("", w) for w in cells[0]]
        if first and LABEL.match(first[0]):
            return True
        second = [MARKER.sub("", w) for w in cells[1]] if len(cells) > 1 else []
        return bool(not cells[0] and second and SUB_ROW.match(second[0]))

    def block(self) -> dict[str, Any]:
        self.close()
        columns = [list(line) for line in self.columns]
        for word, printed, belongs in self.spec.header_moves:
            for line in columns:
                if line[printed].split() and line[printed].split()[0] == word and \
                        len(line[printed].split()) == 1:  # fmt: skip
                    line[printed], line[belongs] = "", f"{line[belongs]} {word}".strip()
                    break
            else:
                raise StructureError(f"header word '{word}' not found in column {printed}")
        header = [" ".join(part for part in col if part) for col in zip(*columns, strict=True)]
        return {"type": "table", "columns": [h.replace("_", "") for h in header] if header else [],
                "rows": self.rows}  # fmt: skip


def is_heading(text: str, lines: int = 1, x0: float = 0.0) -> bool:
    """A heading: one printed line, in capitals ("PART I", "THE FIRST SCHEDULE"), or short
    and set right of the text ("Languages", "[Articles 344(1) and 351]")."""
    plain = MARKER.sub("", text).replace("_", "")
    if lines != 1 or not plain.strip():
        return False
    if not any(c.islower() for c in plain):
        return True
    return x0 > HEADING_X0 and len(plain) < HEADING_MAX and not plain.lstrip("[").startswith("(")


HEADING_X0, HEADING_MAX = 100.0, 70


def _heading_or_paragraph(text: str, lines: Sequence[Line], indent: int) -> dict[str, Any]:
    if is_heading(text, len(lines), lines[0].x0):
        return {"type": "heading", "text": text}
    return _paragraph(text, indent)


_ENDS_SENTENCE = re.compile(r"[.;:,—\]”’\"*)]\s*$")
_REFERENCE_END = re.compile(r"\b(?:clause|clauses|sub-clause|article|articles|section|sections)$")


def _continues(previous: str, text: str) -> bool:
    """A paragraph the line rules split in mid-sentence: "…acquiring" / "of territories",
    "…compared and" / "reconciled with", "…of clause" / "(a) of section 3"."""
    plain = MARKER.sub("", text).lstrip("[")
    if _REFERENCE_END.search(previous) and plain.startswith("("):
        return True
    return not _ENDS_SENTENCE.search(previous) and plain[:1].islower()


def _join(lines: Sequence[str]) -> str:
    text = lines[0]
    for line in lines[1:]:
        text += line if re.search(r"[a-z]-$", text) and line[:1].islower() else " " + line
    return text


def prose_blocks(key: str, prose: Sequence[PositionedLine], by_line: Mapping[int, str],
                 pages: Mapping[int, Any]) -> list[dict[str, Any]]:  # fmt: skip
    """Headings and paragraphs: the extraction's paragraph rule, rejoined where it split a
    sentence; for a list unit (``LINE_LISTS``), one block per printed line."""
    from scripts.constitution.extract import indent_level, paragraphs  # noqa: PLC0415

    if key in LINE_LISTS:
        groups: list[list[Line]] = [[p.line] for p in prose]
    else:
        groups = []
        for paragraph in paragraphs([p.line for p in prose], pages):
            text = by_line[id(paragraph[0])]
            if groups and _continues(_join([by_line[id(x)] for x in groups[-1]]), text):
                groups[-1] += list(paragraph)
            else:
                groups.append(list(paragraph))
    return [
        _heading_or_paragraph(
            _join([by_line[id(x)] for x in group]), group, indent_level(group[0].x0)
        )  # fmt: skip
        for group in groups
    ]


def column_blocks(key: str, lines: Sequence[str], printed: Sequence[PositionedLine],
                  pages: Mapping[int, Any]) -> list[dict[str, Any]]:  # fmt: skip
    by_line = {id(p.line): text for p, text in zip(printed, lines, strict=True)}
    specs = list(TABLES.get(key, ()))
    blocks: list[dict[str, Any]] = []
    prose: list[PositionedLine] = []
    table: _Table | None = None

    def flush_prose() -> None:
        blocks.extend(prose_blocks(key, prose, by_line, pages))
        prose.clear()

    for text, positioned in zip(lines, printed, strict=True):
        norm = _norm(text)
        if table is None and specs and norm.startswith(specs[0].first):
            flush_prose()
            table = _Table(specs.pop(0))
        if table is None:
            prose.append(positioned)
            continue
        table.add(text, tokens(text, positioned), positioned.line.page, positioned.chars)
        if norm.startswith(table.spec.last):
            blocks.append(table.block())
            table = None
    if table is not None:
        if table.spec.last != "\x00end":
            raise StructureError(f"{key}: table from '{table.spec.first}' never ends")
        blocks.append(table.block())
    flush_prose()
    if specs:
        raise StructureError(f"{key}: tables not found: {[s.first for s in specs]}")
    return blocks


# --- the whole step ----------------------------------------------------------------------

STRUCTURED = (
    "article:60", "article:69", "article:159", "schedule_part:first/I", "schedule_part:first/II",
    "schedule_part:second/PART_A", "schedule_part:second/PART_D", "schedule:third",
    "schedule:fourth", "schedule:eighth", "appendix:I",
)  # fmt: skip


def build(record: Mapping[str, Any], printed: Sequence[PositionedLine] | None,
          pages: Mapping[int, Any]) -> dict[str, Any]:  # fmt: skip
    key = record["key"]
    body = record["official_text"].split("\n---\n")[0]
    lines = body.split("\n")
    if record["layout"] == "lines":
        assert printed is not None
        blocks = column_blocks(key, lines, align(lines, printed), pages)
    else:
        blocks = paragraph_blocks(lines, record["indents"])
        blocks = leader_blocks(key, blocks, record["source_pages"]["pdf"][0])
    structure = {"blocks": blocks, "corrections": list(RELOCATIONS.get(key, ()))}
    Structure.model_validate(structure)
    if structure_words(structure) != words(body):
        missing = words(body) - structure_words(structure)
        extra = structure_words(structure) - words(body)
        raise StructureError(f"{key}: words differ; missing {dict(missing)} extra {dict(extra)}")
    return structure


def apply(pdf: Path, records: list[dict[str, Any]], pages: Mapping[int, Any]) -> None:
    """Give the eleven units their structure (in place); refuses if any does not check."""
    chosen = [r for r in records if r["key"] in STRUCTURED]
    if {r["key"] for r in chosen} != set(STRUCTURED):
        raise StructureError("a structured unit is missing from the records")
    spans = [r["source_pages"]["pdf"] for r in chosen if r["layout"] == "lines"]
    needed = sorted({page for first, last in spans for page in range(first, last + 1)})
    positioned = read_positioned(pdf, needed)
    for record in chosen:
        first, last = record["source_pages"]["pdf"]
        printed = [p for page in range(first, last + 1) for p in positioned.get(page, [])]
        record["structure"] = build(record, printed if record["layout"] == "lines" else None, pages)
        record["layout"] = "structured"
        record["extraction_status"] = "complete"
        record["visual_check"] = []
    for record in records:
        record.setdefault("structure", None)
