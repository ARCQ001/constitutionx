"""The machine-readable inventory of the whole Constitution, reconciled from contents and body.

Two independent readings of the approved PDF are compared:

- the printed **contents** (``scripts.constitution.contents``): Preamble, Parts, Chapters,
  sub-headings, every Article (omitted ones marked), Schedules and their parts, Appendices;
- the **body** (``scripts.constitution.body``): the headings actually printed from PDF page 32.

Each contents entry is located in the body. Articles, numbered Parts, Chapters, Schedules and
Appendices are matched by their printed labels, in order. An entry whose label the body does
not print (the body prints Part VIII as ``[THE UNION TERRITORIES]`` with no ``PART VIII``; the
Second Schedule opens with ``PART A`` and no Schedule heading) is located by its contents
title, searched only between its located neighbours, and marked ``located_by: "title"`` with a
note. Nothing is counted from a constant: every count in the output is derived from the lists.

Legal status and review status are separate. ``legal_status`` says only what the edition prints:
``omitted`` (the contents mark it ``Omitted`` — and the body is checked to say so too) or
``text_printed`` (the edition prints its text; that is not a claim about current operation).
Review status lives in the review ledgers and the reconciliation report, never here.

Pages are PDF pages. A printed page number is recorded only for the pages that print one
(``scripts.constitution.pages``); "PDF page − 31" is never written here as a printed page.

    python -m scripts.constitution.inventory --pdf <approved PDF>          # write
    python -m scripts.constitution.inventory --pdf <approved PDF> --check  # compare, write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from pdfminer.pdfpage import PDFPage

from scripts.constitution.body import FIRST_BODY_PAGE, Start, scan
from scripts.constitution.contents import CONTENTS_PAGES, Entry, parse_contents
from scripts.constitution.pages import printed_page_numbers
from scripts.part_iii.model import NOTE_MAX_SIZE, Line
from scripts.part_iii.pdf import read_lines, verify_source
from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR, SOURCE

OUTPUT_NAME = "constitution_inventory.json"
MANIFEST_KEY = "constitution_inventory"
FORMAT = "constitution-inventory-1"

#: How deep each kind sits; an entry's span ends at the next located entry no deeper than it.
_RANK = {
    "preamble": 1,
    "part": 1,
    "chapter": 2,
    "subheading": 3,
    "article": 4,
    "schedule": 1,
    "schedule_part": 2,
    "appendix": 1,
}
_DASH = "—⎯―–"


@dataclass(frozen=True, order=True)
class Position:
    page: int
    line: int


def _norm(text: str) -> str:
    """Letters and digits only, lower case: the comparison key for titles."""
    return re.sub(r"[^0-9a-z]", "", text.lower())


def page_count(pdf: Path) -> int:
    with pdf.open("rb") as handle:
        return sum(1 for _ in PDFPage.get_pages(handle))


def key_of(entry: Entry) -> str:
    """A stable identifier for the entry, independent of its position or title wording."""
    if entry.kind == "preamble":
        return "preamble"
    if entry.kind == "part":
        return f"part:{entry.part}"
    if entry.kind == "chapter":
        return f"chapter:{entry.part}/{entry.chapter}"
    if entry.kind == "article":
        return f"article:{entry.ident}"
    if entry.kind == "schedule":
        return "schedule:" + entry.ident.split()[0].lower()
    if entry.kind == "schedule_part":
        schedule, label = entry.ident.split(", ", 1)
        return f"schedule_part:{schedule.split()[0].lower()}/{label.replace(' ', '_')}"
    if entry.kind == "appendix":
        return "appendix:" + entry.ident.split()[1]
    return f"subheading:{entry.part or ''}/{entry.chapter or ''}/{_norm(entry.title)}"


def body_title(start: Start, lines: Mapping[int, Sequence[Line]]) -> tuple[str, str]:
    """An Article heading's title as the body prints it, and the text after its dash.

    The heading may run over several lines (``379. [Provisions as to …``); it ends at the first
    dash, which the body prints after the title's stop (``.—``).
    """
    page_lines = lines[start.page]
    text = ""
    dash = re.compile(f"[{_DASH}]|\\.-\\s")  # 330A prints an ASCII hyphen: ``…People.- (1)``
    parts: list[str] = []
    for line in page_lines[start.line : start.line + 6]:
        if text and line.dominant_size < NOTE_MAX_SIZE:
            break
        text += (" " if text else "") + line.plain
        head = re.sub(r"^[*\[\s]*\d{1,3}(?: *-?[A-Z]){0,3}\.\s*", "", text)
        parts = dash.split(head, maxsplit=1)
        if len(parts) > 1 and parts[1].strip():
            break  # the dash and the first words after it (``.—`` may end a line)
    title = parts[0].strip() if parts else ""
    rest = parts[1].strip() if len(parts) > 1 else ""
    return title, rest


def _locate_by_title(
    entry: Entry,
    title: str,
    lines: Mapping[int, Sequence[Line]],
    after: Position,
    before: Position,
) -> Position | None:
    """The first body heading line, strictly between ``after`` and ``before``, printing ``title``.

    A heading may be printed over up to three lines, and a Schedule part with its label first
    (``PART A`` then the title). Note lines (smaller type) are never headings.
    """
    wanted = [_norm(title)]
    if entry.kind == "schedule_part":
        label = entry.ident.split(", ", 1)[1]
        wanted.append(_norm(label) + _norm(title))
    wanted = [w for w in wanted if len(w) >= 6]
    if not wanted:
        return None
    for page in range(after.page, before.page + 1):
        page_lines = lines.get(page, [])
        for index, line in enumerate(page_lines):
            here = Position(page, index)
            if (page, index) <= (after.page, after.line) or (page, index) >= (
                before.page,
                before.line,
            ):
                continue
            # a note is printed wholly in small type; a heading in small capitals still has
            # its full-size capitals (``P`` 9pt, ``ROVISIONS`` 7pt)
            if max((run.size for run in line.runs), default=0.0) < NOTE_MAX_SIZE:
                continue
            joined = ""
            for extra in page_lines[index : index + 3]:
                joined += _norm(extra.plain)
                if any(joined.startswith(w) for w in wanted):
                    return here
            # a long title the body words slightly differently further on (``1***``): its first
            # three printed lines agree with the contents' opening
            if len(joined) >= 40 and any(w.startswith(joined) for w in wanted):
                return here
    return None


def _match_articles(toc: Sequence[Entry], body: Sequence[Start]) -> dict[int, Start]:
    """Contents Article index → its body heading, aligned in printed order."""
    toc_ids = [e.ident for e in toc]
    body_ids = [s.ident for s in body]
    matched: dict[int, Start] = {}
    matcher = SequenceMatcher(None, toc_ids, body_ids, autojunk=False)
    for op, a1, a2, b1, _b2 in matcher.get_opcodes():
        if op == "equal":
            for offset in range(a2 - a1):
                matched[a1 + offset] = body[b1 + offset]
    return matched


@dataclass
class _Locator:
    """Where each contents entry starts in the body, and how it was found."""

    toc: Sequence[Entry]
    body: Sequence[Start]
    lines: Mapping[int, Sequence[Line]]
    total: int
    position: dict[int, Position] = field(default_factory=dict)  # contents index → start
    located_by: dict[int, str] = field(default_factory=dict)
    heading: dict[int, Start] = field(default_factory=dict)
    notes: dict[int, list[str]] = field(default_factory=dict)

    def _put(self, i: int, where: Position, how: str, start: Start | None = None) -> None:
        self.position[i] = where
        self.located_by[i] = how
        if start is not None:
            self.heading[i] = start

    def _note(self, i: int, note: str) -> None:
        self.notes.setdefault(i, []).append(note)

    def articles(self) -> None:
        """Articles by number, aligned in printed order."""
        index = [i for i, e in enumerate(self.toc) if e.kind == "article"]
        starts = [s for s in self.body if s.kind == "article"]
        for local, start in _match_articles([self.toc[i] for i in index], starts).items():
            self._put(index[local], Position(start.page, start.line), "heading", start)

    def labelled(self) -> None:
        """The Preamble, Parts, Chapters (within their Part), Schedules and Appendices."""
        found: dict[str, Start] = {}
        part: str | None = None
        for start in self.body:
            if start.kind == "part":
                part = start.ident.removeprefix("Part ")
            key = {
                "preamble": "preamble",
                "part": f"part:{part}",
                "chapter": f"chapter:{part}/{start.ident}",
                "schedule": "schedule:" + start.ident.split()[0].lower(),
                "appendix": "appendix:" + start.ident.split()[-1],
            }.get(start.kind)
            if key is not None:
                found.setdefault(key, start)
        for i, entry in enumerate(self.toc):
            hit = found.get(key_of(entry))
            if hit is not None and i not in self.position:
                self._put(i, Position(hit.page, hit.line), "heading", hit)

    def by_title(self) -> None:
        """Entries whose label the body does not print: by title, between located neighbours."""
        last = Position(FIRST_BODY_PAGE, -1)
        end = Position(self.total, 10_000)
        for i, entry in enumerate(self.toc):
            if i in self.position:
                last = self.position[i]
                continue
            if not entry.title:
                continue  # an untitled Schedule is placed at its first part (below)
            upper = next(
                (self.position[j] for j in range(i + 1, len(self.toc)) if j in self.position), end
            )
            found = _locate_by_title(entry, entry.title, self.lines, last, upper)
            if found is None:
                continue
            self._put(i, found, "title")
            last = found
            if entry.kind in ("part", "chapter", "schedule", "appendix"):
                self._note(
                    i,
                    f"the body prints no '{entry.ident}' label here; located by its contents "
                    f"title on PDF page {found.page}",
                )

    def untitled_schedules(self) -> None:
        """A Schedule printed only through its parts starts with its first part."""
        for i, entry in enumerate(self.toc):
            if entry.kind != "schedule" or i in self.position:
                continue
            parts = [
                j
                for j in range(i + 1, len(self.toc))
                if self.toc[j].part == entry.ident and j in self.position
            ]
            if not parts:
                continue
            first = self.position[parts[0]]
            above = self.lines[first.page][first.line - 1] if first.line > 0 else None
            if above is not None and re.match(r"^\[Articles? \d", above.plain):
                first = Position(first.page, first.line - 1)  # its ``[Articles 59(3), …]``
            self._put(i, first, "title")
            label = self.toc[parts[0]].ident.split(", ", 1)[1]
            self._note(
                i,
                f"the body prints no '{entry.ident}' heading; it opens with its '{label}' on "
                f"PDF page {first.page}",
            )

    def unlocated_omissions(self) -> None:
        for i, entry in enumerate(self.toc):
            if i in self.position or not entry.omitted:
                continue
            within = entry.kind == "article" and any(
                e.kind == "part" and e.part == entry.part and e.omitted for e in self.toc
            )
            self._note(
                i,
                "no body heading: the contents mark it omitted, within an omitted Part"
                if within
                else "no body heading: the contents mark it omitted",
            )

    def spans(self) -> dict[int, tuple[int, int]]:
        """From each located start to the next located start no deeper than it."""
        order = sorted(self.position, key=lambda i: (self.position[i], i))
        spans: dict[int, tuple[int, int]] = {}
        for at, i in enumerate(order):
            start = self.position[i]
            stop_page = self.total
            for j in order[at + 1 :]:
                if _RANK[self.toc[j].kind] <= _RANK[self.toc[i].kind]:
                    nxt = self.position[j]
                    stop_page = nxt.page if nxt.line > 0 else max(start.page, nxt.page - 1)
                    break
            spans[i] = (start.page, stop_page)
        return spans


def _record(
    i: int, entry: Entry, found: _Locator, spans: Mapping[int, tuple[int, int]],
    printed: Mapping[int, int],
) -> dict[str, object]:  # fmt: skip
    record: dict[str, object] = {
        "order": i + 1,
        "key": key_of(entry),
        "kind": entry.kind,
        "ident": entry.ident,
        "title": entry.title,
        "part": entry.part,
        "chapter": entry.chapter,
        "legal_status": "omitted" if entry.omitted else "text_printed",
        "contents_pdf_page": entry.toc_page,
        "contents_printed": entry.printed,
        "body": None,
    }
    if i in found.position:
        first, last = spans[i]
        record["body"] = {
            "pdf_page": found.position[i].page,
            "line": found.position[i].line,
            "end_pdf_page": last,
            "located_by": found.located_by[i],
        }
        record["printed_pages"] = {
            str(p): printed[p] for p in range(first, last + 1) if p in printed
        }
    if entry.kind == "article" and i in found.heading:
        title, after_dash = body_title(found.heading[i], found.lines)
        record["body_title"] = title
        record["body_says_omitted"] = after_dash.startswith("Omitted")
    if found.notes.get(i):
        record["notes"] = found.notes[i]
    return record


def _reconciliation(entries: Sequence[Mapping[str, Any]], found: _Locator) -> dict[str, object]:
    matched = {id(start) for start in found.heading.values()}
    keys = Counter(str(e["key"]) for e in entries)
    articles = [e for e in entries if e["kind"] == "article" and "body_title" in e]
    return {
        "unlocated": [e["key"] for e in entries if e["body"] is None],
        "located_by_title": [
            e["key"] for e in entries if e["body"] and e["body"]["located_by"] == "title"
        ],
        "body_headings_not_in_contents": [
            {"kind": s.kind, "ident": s.ident, "pdf_page": s.page, "text": s.text}
            for s in found.body
            if s.kind == "article" and id(s) not in matched
        ],
        "article_title_differences": [
            {"key": e["key"], "contents": e["title"], "body": e["body_title"]}
            for e in articles
            if _norm(e["body_title"]) != _norm(e["title"])
        ],
        "omission_conflicts": [
            e["ident"]
            for e in articles
            if e["body_says_omitted"] != (e["legal_status"] == "omitted")
        ],
        "duplicate_keys": sorted(k for k, n in keys.items() if n > 1),
    }


def build(pdf: Path) -> dict[str, object]:
    digest = verify_source(pdf)
    total = page_count(pdf)
    lines = read_lines(pdf, tuple(range(1, total + 1)))
    toc = parse_contents({p: lines[p] for p in CONTENTS_PAGES})
    body = scan({p: lines[p] for p in range(FIRST_BODY_PAGE, total + 1)})
    printed = printed_page_numbers(pdf, tuple(range(1, total + 1)))

    found = _Locator(toc, body, lines, total)
    found.articles()
    found.labelled()
    found.by_title()
    found.untitled_schedules()
    found.unlocated_omissions()
    spans = found.spans()
    entries = [_record(i, entry, found, spans, printed) for i, entry in enumerate(toc)]
    counts = Counter(str(e["kind"]) for e in entries)
    omitted = Counter(str(e["kind"]) for e in entries if e["legal_status"] == "omitted")
    return {
        "format": FORMAT,
        "source": {
            **SOURCE,
            "sha256": digest,
            "pdf_pages": total,
            "contents_pdf_pages": [CONTENTS_PAGES[0], CONTENTS_PAGES[-1]],
            "body_first_pdf_page": FIRST_BODY_PAGE,
        },
        "pages": (
            "PDF pages. printed_page_numbers lists only the pages that print a number; no "
            "other printed page is implied"
        ),
        "printed_page_numbers": {str(p): printed[p] for p in sorted(printed)},
        "counts": {
            "by_kind": dict(sorted(counts.items())),
            "omitted_by_kind": dict(sorted(omitted.items())),
        },
        "reconciliation": _reconciliation(entries, found),
        "entries": entries,
    }


def render(inventory: Mapping[str, object]) -> bytes:
    return (json.dumps(inventory, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument(
        "--check", action="store_true", help="compare with the committed file; write nothing"
    )
    args = parser.parse_args(argv)
    inventory = build(args.pdf)
    data = render(inventory)
    path = PROCESSED_DIR / OUTPUT_NAME
    recon = inventory["reconciliation"]
    assert isinstance(recon, dict)
    summary = (
        f"{inventory['counts']}\n"
        f"unlocated: {recon['unlocated']}\n"
        f"located by title: {recon['located_by_title']}\n"
        f"body headings not in contents: {len(recon['body_headings_not_in_contents'])}\n"
        f"article title differences: {len(recon['article_title_differences'])}\n"
        f"omission conflicts: {recon['omission_conflicts']}\n"
        f"duplicate keys: {recon['duplicate_keys']}\n"
    )
    sys.stdout.write(summary)
    if args.check:
        same = path.exists() and path.read_bytes() == data
        sys.stdout.write("up to date\n" if same else "DIFFERS from the committed inventory\n")
        return 0 if same else 1
    path.write_bytes(data)
    manifest_path = PROCESSED_DIR / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[MANIFEST_KEY] = {
        "path": f"backend/data/processed/{OUTPUT_NAME}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "format": FORMAT,
        "source": {"sha256": inventory["source"]["sha256"]},  # type: ignore[index]
        "counts": inventory["counts"],
        "status": "source inventory; not content review",
    }
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    sys.stdout.write(f"wrote {OUTPUT_NAME}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
