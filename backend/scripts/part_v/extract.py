"""Part V, Chapter I (The Executive): the Articles the Prime Minister role cites — review material.

The same deterministic pipeline as Part III (``scripts.part_iii``: line reading, page split,
segmentation, official text, footnote matching and the record grammar), run over two
contiguous sections of the approved PDF, each cut at printed boundaries:

- **Articles 52–53**, PDF page 57: the Part and Chapter titles at the top are dropped
  (headings, not text; the Chapter title's small capitals would otherwise read as a
  footnote line), and the page stops at Article 54, with the notes at its foot (both belong
  to Article 54).
- **Articles 74–78**, PDF pages 65–67: from the "Council of Ministers" sub-heading; page 67
  stops at the ``CHAPTER II`` heading (Article 79 onward, and its notes, which belong to
  Article 80).

Each section's assembly refuses to write anything unless its Articles are exactly the
expected ones in order and every footnote marker has its note and every kept note is used.
Contents pages 7–9 give the titles. Articles 54–73 are **not** extracted: Article 60 (and 69)
prints the oath's alternatives stacked ("swear in the name of God" over "solemnly affirm"), a
layout the pipeline has no faithful rule for, so it refuses rather than guess.

Printed pages are not printed as text lines here; they are derived with the offset ADR 0012
established for this PDF (printed = PDF − 31) and must be confirmed in review. Nothing is
marked verified; this output is kept apart from the Part III files.

    python -m scripts.part_v.extract --pdf <approved PDF>            # writes the files
    python -m scripts.part_v.extract --pdf <approved PDF> --verify   # compares, writes nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from scripts.part_iii.model import Line
from scripts.part_iii.pages import ExtractionError
from scripts.part_iii.pdf import LAPARAMS, read_lines, verify_source
from scripts.part_iii.pipeline import RULES, Extraction, assemble
from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR
from scripts.part_iii.toc import toc_titles

EXTRACTOR_VERSION = "1"
OUTPUT_NAME = "part_v_executive_articles.jsonl"
MANIFEST_KEY = "part_v_executive_articles"
CONTENTS_PAGES = (7, 8, 9)


@dataclass(frozen=True)
class Section:
    pages: tuple[int, ...]
    numbers: tuple[str, ...]
    drop_titles: tuple[str, ...]  # exact title lines at the top of the first page
    starts_with: str | None  # the first page must begin with this sub-heading
    stop_at: str  # the last page is cut at the first line starting with this


SECTIONS = (
    Section((57,), ("52", "53"), ("PART V", "THE UNION", "CHAPTER I.—THE EXECUTIVE"), None, "54."),
    Section((65, 66, 67), ("74", "75", "76", "77", "78"), (), "Council of Ministers", "CHAPTER II"),
)
EXPECTED_NUMBERS = tuple(n for section in SECTIONS for n in section.numbers)
PAGES = tuple(p for section in SECTIONS for p in section.pages)


def section_lines(section: Section, lines: Mapping[int, Sequence[Line]]) -> dict[int, list[Line]]:
    """The section's lines, cut at its printed boundaries; refuses if they are not there."""
    kept = {page: list(lines[page]) for page in section.pages}
    first, last = section.pages[0], section.pages[-1]
    top = [line.plain for line in kept[first][: len(section.drop_titles)]]
    if top != list(section.drop_titles):
        raise ExtractionError(f"PDF page {first}: the titles are not {section.drop_titles}")
    kept[first] = kept[first][len(section.drop_titles) :]
    if section.starts_with and (not kept[first] or kept[first][0].plain != section.starts_with):
        raise ExtractionError(f"PDF page {first}: does not begin with '{section.starts_with}'")
    stop = next(
        (i for i, line in enumerate(kept[last]) if line.plain.startswith(section.stop_at)), None
    )
    if stop is None:
        raise ExtractionError(f"PDF page {last}: no '{section.stop_at}' line to stop at")
    kept[last] = kept[last][:stop]
    return kept


PART, CHAPTER = "V", "I"

#: Paragraph breaks the shared Part III pipeline puts where the page has none: (Article, the
#: text around the false break, the same text joined). Each must occur exactly once; the words
#: never change. Evidence: PDF 65 prints Article 74(2) as one paragraph, its second line
#: ("Ministers to the President …") at the left margin, as every continuation line is.
LAYOUT_CORRECTIONS: tuple[tuple[str, str, str], ...] = (
    ("74", "advice was tendered by\nMinisters to the President",
     "advice was tendered by Ministers to the President"),
)  # fmt: skip


def _part_v_record(record: dict[str, object]) -> dict[str, object]:
    """The shared pipeline's record, placed in Part V, Chapter I, with its derived page numbers
    labelled as derived (owner decision, 20 Oct 2026) and the listed layout corrections made."""
    text = str(record["official_text"])
    for number, before, after in LAYOUT_CORRECTIONS:
        if record["number"] == number:
            if text.count(before) != 1:
                raise ExtractionError(f"Article {number}: the layout correction does not apply")
            text = text.replace(before, after)
    pages = record["source_pages"]
    assert isinstance(pages, dict)
    return {
        **record,
        "part": PART,
        "chapter": CHAPTER,
        "official_text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "source_pages": {"pdf": pages["pdf"], "derived_printed": pages["printed"]},
    }


def extract(pdf: Path) -> tuple[str, Extraction]:
    digest = verify_source(pdf)
    lines = read_lines(pdf, (*CONTENTS_PAGES, *PAGES))
    titles = toc_titles([line for page in CONTENTS_PAGES for line in lines[page]], EXPECTED_NUMBERS)
    parts = [assemble(section_lines(s, lines), titles, s.numbers, frozenset()) for s in SECTIONS]
    records = [_part_v_record(r) for part in parts for r in part.records]
    return digest, Extraction(
        records,
        [n for part in parts for n in part.subheading_notes],
        [a for part in parts for a in part.anomalies] + paragraph_breaks(records),
    )


_ENDS = (".", ":", ";", ",", "—", "]", "-", "–")
_STARTS = ("(", "[", "*")


def paragraph_breaks(records: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """Paragraphs split mid-sentence (a wide printed gap read as a new paragraph). Nothing is
    corrected (as printed, H5); each is listed for the reviewer to confirm."""
    found: list[dict[str, object]] = []
    for item in records:
        body = str(item["official_text"]).split("\n---\n", 1)[0].splitlines()
        for line, after in zip(body, body[1:], strict=False):
            if not line.rstrip().endswith(_ENDS) and not after.startswith(_STARTS):
                found.append(
                    {
                        "article": item["number"],
                        "context": f"{line[-24:]} ⏎ {after[:24]}",
                        "kind": "paragraph_break_mid_sentence",
                    }
                )
    return found


def serialise(digest: str, extraction: Extraction) -> tuple[bytes, dict[str, object]]:
    jsonl = b"".join(
        json.dumps(item, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n"
        for item in extraction.records
    )
    entry: dict[str, object] = {
        "source": {"sha256": digest},
        "extractor": {
            "command": "python -m scripts.part_v.extract --pdf <approved PDF>",
            "version": EXTRACTOR_VERSION,
            "pdfminer.six": version("pdfminer.six"),
            "laparams": LAPARAMS,
            "rules": list(RULES),
            "scope": "Part V, Chapter I: Articles 52-53 (PDF 57, cut at Article 54) and "
            "74-78 (PDF 65-67, from 'Council of Ministers', cut at 'CHAPTER II'); "
            "Articles 54-73 not extracted (stacked oath layout in Articles 60 and 69)",
            "printed_pages": "not printed on these pages; source_pages.derived_printed is PDF page"
            " - 31 (ADR 0012), a labelled derived reference only (owner decision, 20 Oct 2026)",
            "placement": "part V, chapter I (the shared pipeline's 'III' and null replaced)",
            "layout_corrections": [
                {"article": n, "before": b, "after": a} for n, b, a in LAYOUT_CORRECTIONS
            ],
        },
        "output": {
            "path": f"backend/data/processed/{OUTPUT_NAME}",
            "sha256": hashlib.sha256(jsonl).hexdigest(),
            "records": len(extraction.records),
            "numbers": [item["number"] for item in extraction.records],
            "verification": "none: unreviewed extraction output",
        },
        "subheading_notes": extraction.subheading_notes,
        "anomalies": extraction.anomalies,
    }
    return jsonl, entry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    try:
        digest, extraction = extract(args.pdf)
    except ExtractionError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    jsonl, entry = serialise(digest, extraction)
    manifest_path = PROCESSED_DIR / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.verify:
        same = (PROCESSED_DIR / OUTPUT_NAME).read_bytes() == jsonl and manifest.get(
            MANIFEST_KEY
        ) == json.loads(json.dumps(entry))
        sys.stdout.write("identical\n" if same else "DIFFERS\n")
        return 0 if same else 1
    (PROCESSED_DIR / OUTPUT_NAME).write_bytes(jsonl)
    manifest[MANIFEST_KEY] = entry
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    sys.stdout.write(f"wrote {OUTPUT_NAME}: {len(extraction.records)} Articles\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
