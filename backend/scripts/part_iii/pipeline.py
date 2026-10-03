"""The Part III extraction pipeline and its deterministic output (ADR 0012, A4).

``assemble`` turns page lines into records and fails, writing nothing, unless:
the Articles are exactly the 30 expected, in order; the omitted ones are
exactly 31, 31D and 32A, both in the body and in the contents; every marker has
its note and every note on the pages is used; and every record conforms to
REQ-CNT-010. Nothing is marked verified: extraction produces review material
(A5, OA16).

Output is byte-for-byte deterministic: one JSON object per line with sorted
keys, and a manifest with sorted keys and no timestamp, so two runs over the
same file give identical bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from scripts.part_iii.articles import (
    EXPECTED_NUMBERS,
    EXPECTED_OMITTED,
    PRINTED_PAGE_OFFSET,
    heading_notes,
    hyphen_joins,
    official_text,
    record,
    segment,
)
from scripts.part_iii.grammar import record_problems
from scripts.part_iii.model import Line, collapse
from scripts.part_iii.pages import ExtractionError, Page, blocks, split_page
from scripts.part_iii.pdf import LAPARAMS, read_lines, verify_source
from scripts.part_iii.toc import toc_titles

EXTRACTOR_VERSION = "1"
PART_III_PAGES = tuple(range(37, 52))
CONTENTS_PAGES = (5, 6)
OUTPUT_NAME = "part_iii_articles.jsonl"
MANIFEST_NAME = "manifest.json"
MANIFEST_KEY = "part_iii_articles"
SOURCE = {
    "authority": "Government of India, Ministry of Law and Justice, Legislative Department",
    "document": "The Constitution of India",
    "citation": "The Constitution of India [As on 1st May, 2026] 2026",
    "version": "2026-05-01",
    "effective_date": "2026-05-01",
}
RULES = (
    "Lines join with one space, or with none after a line ending in a hyphen or an em dash.",
    "Whitespace runs collapse to one space (PDF justification, not text).",
    "Italic stretches are written _..._; italic stretches without a letter or digit are plain.",
    "Bold is not marked; the bold heading is the title.",
    "Superscript markers become [^n], numbered per Article by first appearance (H1, H3, H4).",
    "Each note is one line '[^n]: <text>'; its printed line breaks are joined by the same rules.",
    "Centred sub-headings, the omitted sub-heading's asterisks and page numbers are not text.",
    "Omitted Articles take their title from the contents, which print '—Omitted.' (A2).",
    "Nothing is corrected: spelling, punctuation, brackets and numbering are as printed (H5).",
)
_NO_SPACE = re.compile(r"[A-Za-z][,.]_?\d")


@dataclass(frozen=True)
class Extraction:
    records: list[dict[str, object]]
    subheading_notes: list[dict[str, object]]
    anomalies: list[dict[str, object]]


def extract(pdf: Path) -> tuple[str, Extraction]:
    """The approved PDF's SHA-256 and its Part III extraction."""
    digest = verify_source(pdf)
    lines = read_lines(pdf, (*CONTENTS_PAGES, *PART_III_PAGES))
    titles = toc_titles([line for page in CONTENTS_PAGES for line in lines[page]], EXPECTED_NUMBERS)
    return digest, assemble({page: lines[page] for page in PART_III_PAGES}, titles)


def assemble(
    page_lines: Mapping[int, Sequence[Line]],
    titles: Mapping[str, str],
    expected: Sequence[str] = EXPECTED_NUMBERS,
    expected_omitted: frozenset[str] = EXPECTED_OMITTED,
) -> Extraction:
    pages = {number: split_page(number, page_lines[number]) for number in sorted(page_lines)}
    articles, headings = segment(blocks([pages[number] for number in sorted(pages)]), expected)
    used: set[tuple[int, str]] = set()
    records = [
        record(article, official_text(article, pages, used), titles[article.number])
        for article in articles
    ]
    subheading_notes = heading_notes(headings, pages, used)
    unused = sorted(
        (page.number, label)
        for page in pages.values()
        for label in page.notes
        if (page.number, label) not in used
    )
    if unused:
        raise ExtractionError(f"notes no marker points to: {unused}")
    _check_omitted(records, titles, expected_omitted)
    for item in records:
        if problems := record_problems(item):
            raise ExtractionError(f"Article {item['number']}: {problems}")
    joins = {article.number: hyphen_joins(article) for article in articles}
    return Extraction(records, subheading_notes, anomalies(records, titles, pages, joins))


def _check_omitted(
    records: Sequence[Mapping[str, object]], titles: Mapping[str, str], expected: frozenset[str]
) -> None:
    in_body = {str(item["number"]) for item in records if item["omitted"]}
    in_contents = {number for number, title in titles.items() if "Omitted" in title}
    if not in_body == in_contents == expected:
        raise ExtractionError(
            f"omitted in body {sorted(in_body)}, in contents {sorted(in_contents)}"
        )


def _normalised(title: str) -> str:
    """For the cross-check only: spacing and a closing stop aside, the titles must match."""
    return collapse(title).removesuffix(".")


def anomalies(
    records: Sequence[Mapping[str, object]],
    titles: Mapping[str, str],
    pages: Mapping[int, Page],
    joins: Mapping[str, list[str]],
) -> list[dict[str, object]]:
    """What a reviewer should look at: reproduced as printed, never corrected (H5)."""
    found: list[dict[str, object]] = []
    for page in pages.values():
        for note in page.notes.values():
            if note.label_without_stop:
                found.append(
                    {
                        "kind": "note_label_without_full_stop",
                        "printed_page": page.number - PRINTED_PAGE_OFFSET,
                        "label": note.label,
                    }
                )
    for item in records:
        number, text = str(item["number"]), str(item["official_text"])
        if not item["omitted"] and _normalised(str(item["title"])) != _normalised(titles[number]):
            found.append(
                {
                    "kind": "title_differs_from_contents",
                    "article": number,
                    "body": item["title"],
                    "contents": titles[number],
                }
            )
        found += [
            {"kind": "hyphen_line_join", "article": number, "joined": join}
            for join in joins[number]
        ]
        for match in _NO_SPACE.finditer(text):
            context = text[max(match.start() - 12, 0) : match.end() + 8]
            found.append({"kind": "no_space_before_digit", "article": number, "context": context})
        if "ibid" in text.partition("\n---\n")[2]:
            found.append({"kind": "note_cites_ibid", "article": number})
    return found


def serialise(digest: str, extraction: Extraction) -> tuple[bytes, dict[str, object]]:
    """The JSONL file's bytes and the manifest entry describing it."""
    lines = [
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for item in extraction.records
    ]
    jsonl = ("\n".join(lines) + "\n").encode("utf-8")
    entry: dict[str, object] = {
        "source": {
            **SOURCE,
            "sha256": digest,
            "part_iii_pdf_pages": [PART_III_PAGES[0], PART_III_PAGES[-1]],
            "part_iii_printed_pages": [
                PART_III_PAGES[0] - PRINTED_PAGE_OFFSET,
                PART_III_PAGES[-1] - PRINTED_PAGE_OFFSET,
            ],
            "contents_pdf_pages": list(CONTENTS_PAGES),
        },
        "extractor": {
            "command": "python -m scripts.extract_part_iii --pdf <approved PDF>",
            "version": EXTRACTOR_VERSION,
            "pdfminer.six": version("pdfminer.six"),
            "laparams": LAPARAMS,
            "rules": list(RULES),
        },
        "output": {
            "path": f"backend/data/processed/{OUTPUT_NAME}",
            "sha256": hashlib.sha256(jsonl).hexdigest(),
            "records": len(extraction.records),
            "numbers": [item["number"] for item in extraction.records],
            "omitted": [item["number"] for item in extraction.records if item["omitted"]],
            "verification": "none: unreviewed extraction output (ADR 0012 A5, OA16)",
        },
        "subheading_notes": extraction.subheading_notes,
        "anomalies": extraction.anomalies,
    }
    return jsonl, entry


def manifest_bytes(existing: Mapping[str, object], entry: Mapping[str, object]) -> bytes:
    """The whole manifest with this entry set; other entries are kept as they are."""
    merged = {**existing, MANIFEST_KEY: entry}
    return (json.dumps(merged, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
