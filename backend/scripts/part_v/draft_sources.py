"""Draft extraction of the further sources the Prime Minister role needs — review material only.

The owner authorised retrieval and **draft** extraction (19 Oct 2026), not verification or
publication. Same deterministic pipeline as Part III, run over independent sections of the
approved PDF, each cut at printed Article headings:

- a section starts at a line beginning with its first Article's number and stops at the line
  beginning with the next Article's number (or a heading);
- footnotes on a boundary page that belong to an Article outside the section (the pipeline
  reports them as notes no marker points to) are dropped, and only those;
- a section that still cannot be assembled faithfully is **isolated**: its pages and reason
  are recorded for visual verification, and it blocks no other section.

Isolated by design: Articles 60 and 69 (the oath's alternatives printed stacked) and the
Second, Third and Tenth Schedules (forms, tables and oaths, not Articles). Their raw page text
is kept with provenance for a reviewer to compare with the page images; it is not official text.

Output: ``data/processed/pm_sources_draft.jsonl`` (Article records in the extraction's shape)
and the manifest entry ``pm_sources_draft`` (sections, isolated passages, anomalies). The
reviewed seven-Article Part V file is not touched. Nothing is marked verified.

    python -m scripts.part_v.draft_sources --pdf <approved PDF>
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.part_iii.model import NOTE_MAX_SIZE, Line
from scripts.part_iii.pages import (
    ExtractionError,
    note_label,
)
from scripts.part_iii.pdf import read_lines, verify_source
from scripts.part_iii.pipeline import Extraction, assemble
from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR
from scripts.part_iii.toc import toc_titles

OUTPUT_NAME = "pm_sources_draft.jsonl"
MANIFEST_KEY = "pm_sources_draft"
CONTENTS_PAGES = tuple(range(5, 30))


@dataclass(frozen=True)
class Section:
    name: str
    pages: tuple[int, ...]
    numbers: tuple[str, ...]
    start_at: str  # first page: drop the lines before the first starting with this
    stop_at: str | None  # last page: drop this line and everything after it


SECTIONS = (
    Section(
        "Articles 54-59", tuple(range(57, 60)), tuple(str(n) for n in range(54, 60)), "54.", "60."
    ),
    Section(
        "Articles 61-68", tuple(range(60, 63)), tuple(str(n) for n in range(61, 69)), "61.", "69."
    ),
    Section("Articles 70-73", (63, 64), ("70", "71", "72", "73"), "70.", None),
    Section("Articles 85-88", (71, 72), ("85", "86", "87", "88"), "85.", "89."),
    Section(
        "Articles 111-117",
        tuple(range(82, 87)),
        tuple(str(n) for n in range(111, 118)),
        "111.",
        "118.",
    ),
    Section("Article 123", (87, 88), ("123",), "123.", "124."),
    Section("Article 352", tuple(range(239, 242)), ("352",), "352.", "353."),
    Section("Article 356", tuple(range(242, 246)), ("356",), "356.", "357."),
    Section("Article 360", tuple(range(248, 251)), ("360",), "360.", "361."),
)
ISOLATED = (
    ("Article 60", (59, 60), "the oath's alternatives are printed stacked; no faithful text rule"),
    ("Article 69", (62,), "the oath's alternatives are printed stacked; no faithful text rule"),
    (
        "Second Schedule",
        tuple(range(285, 300)),
        "a Schedule of salaries and allowances, not Articles",
    ),
    ("Third Schedule", tuple(range(300, 304)), "forms of oaths and affirmations, printed as forms"),
    ("Tenth Schedule", tuple(range(376, 380)), "a Schedule of paragraphs, not Articles"),
)


def _starts(line: Line, prefix: str) -> bool:
    """The line begins with ``prefix``, allowing a leading footnote marker ("1[", "[")."""
    plain = line.plain.lstrip()
    return plain.startswith(prefix) or re.sub(r"^\d{0,2}\[", "", plain).startswith(prefix)


def _drop_notes(lines: list[Line], labels: set[str]) -> list[Line]:
    """Remove whole note groups with these labels (label line and its continuations)."""
    kept: list[Line] = []
    dropping = False
    for line in lines:
        if line.dominant_size < NOTE_MAX_SIZE:
            found = note_label(line)
            if found is not None:
                dropping = found[0] in labels
            if dropping:
                continue
        else:
            dropping = False
        kept.append(line)
    return kept


def section_lines(section: Section, lines: Mapping[int, Sequence[Line]]) -> dict[int, list[Line]]:
    kept = {page: list(lines[page]) for page in section.pages}
    first, last = section.pages[0], section.pages[-1]
    start = next((i for i, ln in enumerate(kept[first]) if _starts(ln, section.start_at)), None)
    if start is None:
        raise ExtractionError(f"PDF page {first}: no line starting '{section.start_at}'")
    body_and_notes = kept[first]
    notes = [ln for ln in body_and_notes[:start] if ln.dominant_size < NOTE_MAX_SIZE]
    kept[first] = body_and_notes[start:]
    if notes and not any(ln.dominant_size < NOTE_MAX_SIZE for ln in kept[first]):
        kept[first] += notes  # a page whose notes sit above the cut keeps them
    if section.stop_at is not None:
        stop = next((i for i, ln in enumerate(kept[last]) if _starts(ln, section.stop_at)), None)
        if stop is None:
            raise ExtractionError(f"PDF page {last}: no line starting '{section.stop_at}'")
        tail_notes = [ln for ln in kept[last][stop:] if ln.dominant_size < NOTE_MAX_SIZE]
        kept[last] = kept[last][:stop] + tail_notes
    return kept


def assemble_section(
    section: Section, lines: Mapping[int, Sequence[Line]], titles: Mapping[str, str]
) -> Extraction:
    pages = section_lines(section, lines)
    for _ in range(4):  # drop notes that belong outside the section, then retry
        try:
            return assemble(pages, titles, section.numbers, frozenset())
        except ExtractionError as error:
            found = re.search(r"notes no marker points to: (\[.*\])", str(error))
            if not found:
                raise
            unused = ast.literal_eval(found.group(1))  # [(page, label), ...]
            for page, label in unused:
                pages[page] = _drop_notes(pages[page], {label})
    raise ExtractionError(f"{section.name}: notes could not be matched")


def extract(pdf: Path) -> tuple[str, list[dict[str, object]], dict[str, object]]:
    digest = verify_source(pdf)
    wanted_pages = sorted({p for s in SECTIONS for p in s.pages} | set(CONTENTS_PAGES))
    lines = read_lines(pdf, wanted_pages)
    numbers = [n for s in SECTIONS for n in s.numbers]
    titles = toc_titles([ln for page in CONTENTS_PAGES for ln in lines[page]], numbers)
    records: list[dict[str, object]] = []
    sections: list[dict[str, object]] = []
    isolated: list[dict[str, object]] = [
        {"item": name, "pdf_pages": list(pages), "reason": reason, "status": "visual verification"}
        for name, pages, reason in ISOLATED
    ]
    anomalies: list[dict[str, object]] = []
    for section in SECTIONS:
        try:
            extraction = assemble_section(section, lines, titles)
        except ExtractionError as error:
            isolated.append(
                {
                    "item": section.name,
                    "pdf_pages": list(section.pages),
                    "reason": f"extraction refused: {error}",
                    "status": "visual verification",
                }
            )
            sections.append({"name": section.name, "result": "isolated"})
            continue
        records += extraction.records
        anomalies += extraction.anomalies
        sections.append(
            {"name": section.name, "result": "extracted", "numbers": list(section.numbers)}
        )
    entry: dict[str, object] = {
        "source": {"sha256": digest},
        "status": "draft extraction, unreviewed; not verified, not published (owner, 2026-10-19)",
        "pages": "PDF pages; any reference page in a record is derived (PDF page - 31)",
        "sections": sections,
        "isolated": isolated,
        "anomalies": anomalies,
    }
    return digest, records, entry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        _, records, entry = extract(args.pdf)
    except ExtractionError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    jsonl = b"".join(
        json.dumps(r, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n" for r in records
    )
    entry["output"] = {
        "path": f"backend/data/processed/{OUTPUT_NAME}",
        "sha256": hashlib.sha256(jsonl).hexdigest(),
        "records": len(records),
        "numbers": [r["number"] for r in records],
    }
    (PROCESSED_DIR / OUTPUT_NAME).write_bytes(jsonl)
    manifest_path = PROCESSED_DIR / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[MANIFEST_KEY] = entry
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    out = entry["sections"]
    sys.stdout.write(f"wrote {OUTPUT_NAME}: {len(records)} Articles\n")
    for s in out:  # type: ignore[attr-defined]
        sys.stdout.write(f"  {s['name']}: {s['result']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
