"""The Part III extraction pipeline and its deterministic output (ADR 0012, A4).

``assemble`` turns page lines into records and fails, writing nothing, unless:
the Articles are exactly the 30 expected, in order; the omitted ones are
exactly 31, 31D and 32A, both in the body and in the contents; every marker has
its note and every note on the pages is used; and every record conforms to
REQ-CNT-010. Nothing is marked verified: extraction produces review material
(A5, OA16).

The same run groups the Articles under the printed sub-headings and writes the
Learn module records (ADR 0013, P4; ``scripts.part_iii.modules``) to their own
file and manifest entry. The Part III file and entry are unchanged by that.

Output is byte-for-byte deterministic: one JSON object per line with sorted
keys, and a manifest with sorted keys and no timestamp, so two runs over the
same file give identical bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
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
from scripts.part_iii.modules import (
    EXPECTED_HEADINGS,
    PART_TITLE,
    group_by_heading,
    module_problems,
    module_records,
)
from scripts.part_iii.pages import ExtractionError, Page, blocks, split_page
from scripts.part_iii.pdf import LAPARAMS, read_lines, verify_source
from scripts.part_iii.source import (
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
    SOURCE,
)

__all__ = [
    "LEARN_MANIFEST_KEY",
    "LEARN_OUTPUT_NAME",
    "MANIFEST_KEY",
    "MANIFEST_NAME",
    "OUTPUT_NAME",
    "Extraction",
    "assemble",
    "extract",
    "learn_modules",
]
from scripts.part_iii.toc import toc_titles

EXTRACTOR_VERSION = "1"
PART_III_PAGES = tuple(range(37, 52))
CONTENTS_PAGES = (5, 6)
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
MODULES_VERSION = "1"
MODULE_RULES = (
    "One module per titled printed sub-heading of Part III, in printed order (ADR 0013, A1, A4).",
    "The title is the body sub-heading exactly as printed, brackets included (A2).",
    "The omitted sub-heading '* * * *' is no module; it is listed under unmapped_headings (A1).",
    "Every module's topic is 'Fundamental Rights' (A3); objective and body are null (P3).",
    "article_numbers: the Articles printed under the heading, less those marked omitted (A8).",
    "source_checksum names the approved PDF as content_source.checksum does (P1).",
    "review_sha256: SHA-256 of the record's canonical JSON without that field (A10).",
)
_NO_SPACE = re.compile(r"[A-Za-z][,.]_?\d")


@dataclass(frozen=True)
class Extraction:
    records: list[dict[str, object]]
    subheading_notes: list[dict[str, object]]
    anomalies: list[dict[str, object]]
    modules: list[dict[str, object]] = field(default_factory=list)
    unmapped_headings: list[dict[str, object]] = field(default_factory=list)


def extract(pdf: Path) -> tuple[str, Extraction]:
    """The approved PDF's SHA-256 and its Part III extraction."""
    digest = verify_source(pdf)
    lines = read_lines(pdf, (*CONTENTS_PAGES, *PART_III_PAGES))
    titles = toc_titles([line for page in CONTENTS_PAGES for line in lines[page]], EXPECTED_NUMBERS)
    part_iii = {page: lines[page] for page in PART_III_PAGES}
    extraction = assemble(part_iii, titles)
    modules, unmapped = learn_modules(part_iii, extraction.records, digest)
    return digest, replace(extraction, modules=modules, unmapped_headings=unmapped)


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


def learn_modules(
    page_lines: Mapping[int, Sequence[Line]],
    records: Sequence[Mapping[str, object]],
    digest: str,
    expected: Sequence[tuple[str, tuple[str, ...]]] = EXPECTED_HEADINGS,
    part_title: Sequence[str] = PART_TITLE,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The Learn module records from the sub-headings, and the unmapped omitted heading.

    Fails, writing nothing, unless the headings group exactly the extracted
    Articles in order, as ``expected``, and every record checks (ADR 0013).
    """
    pages = [split_page(number, page_lines[number]) for number in sorted(page_lines)]
    groups = group_by_heading(blocks(pages), part_title)
    grouped = tuple(number for group in groups for number in group.articles)
    if grouped != tuple(str(item["number"]) for item in records):
        raise ExtractionError(f"the sub-headings group Articles {grouped}, not the extracted ones")
    omitted = frozenset(str(item["number"]) for item in records if item["omitted"])
    modules, unmapped = module_records(groups, omitted, digest, expected)
    for item in modules:
        if problems := module_problems(item, omitted):
            raise ExtractionError(f"module {item['order_index']}: {problems}")
    return modules, unmapped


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
    jsonl = _jsonl(extraction.records)
    entry: dict[str, object] = {
        "source": _source_entry(digest),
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


def serialise_modules(
    digest: str, extraction: Extraction, articles_jsonl: bytes
) -> tuple[bytes, dict[str, object]]:
    """The Learn module file's bytes and its manifest entry (ADR 0013, P4)."""
    jsonl = _jsonl(extraction.modules)
    linked = {number for item in extraction.modules for number in _numbers(item)}
    entry: dict[str, object] = {
        "source": _source_entry(digest),
        "extractor": {
            "command": "python -m scripts.extract_part_iii --pdf <approved PDF>",
            "version": MODULES_VERSION,
            "pdfminer.six": version("pdfminer.six"),
            "laparams": LAPARAMS,
            "rules": list(MODULE_RULES),
        },
        "derived_from": {
            "path": f"backend/data/processed/{OUTPUT_NAME}",
            "sha256": hashlib.sha256(articles_jsonl).hexdigest(),
        },
        "output": {
            "path": f"backend/data/processed/{LEARN_OUTPUT_NAME}",
            "sha256": hashlib.sha256(jsonl).hexdigest(),
            "records": len(extraction.modules),
            "titles": [item["title"] for item in extraction.modules],
            "relations": sum(len(_numbers(item)) for item in extraction.modules),
            "not_linked": [
                item["number"] for item in extraction.records if item["number"] not in linked
            ],
            "verification": "none: unreviewed extraction output (ADR 0013 A9, A10)",
        },
        "unmapped_headings": extraction.unmapped_headings,
    }
    return jsonl, entry


def _numbers(item: Mapping[str, object]) -> list[str]:
    numbers = item["article_numbers"]
    return [str(number) for number in numbers] if isinstance(numbers, list) else []


def _jsonl(items: Sequence[Mapping[str, object]]) -> bytes:
    lines = [
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for item in items
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _source_entry(digest: str) -> dict[str, object]:
    return {
        **SOURCE,
        "sha256": digest,
        "part_iii_pdf_pages": [PART_III_PAGES[0], PART_III_PAGES[-1]],
        "part_iii_printed_pages": [
            PART_III_PAGES[0] - PRINTED_PAGE_OFFSET,
            PART_III_PAGES[-1] - PRINTED_PAGE_OFFSET,
        ],
        "contents_pdf_pages": list(CONTENTS_PAGES),
    }


def manifest_bytes(
    existing: Mapping[str, object],
    entry: Mapping[str, object],
    more: Mapping[str, Mapping[str, object]] | None = None,
) -> bytes:
    """The whole manifest with this entry (and ``more``) set; others are kept as they are."""
    merged = {**existing, MANIFEST_KEY: entry, **(more or {})}
    return (json.dumps(merged, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
