"""The committed Learn module records, read and checked before any use (ADR 0013, P4, A10).

The module loader, the module review ledger, the review sheet and the stage 12
checks all start here, and nothing proceeds unless the files are exactly what
the extraction wrote:

- the manifest's ``learn_modules`` entry describes this very file: its
  ``output.sha256`` is the SHA-256 of the JSONL bytes, and its record and
  relation counts are the file's;
- the source fingerprint is the approved PDF's (P1);
- ``derived_from`` names the committed Part III extraction, and its checksum is
  both that file's SHA-256 and the one the ``part_iii_articles`` entry records;
- every line is a JSON object, and the records pass ``modules_problems``: the
  eight ADR 0013 modules in printed order, their headings, pages, printed and
  linked Articles (31, 31D and 32A never linked), types, empty objective and
  body, the approved source, and each ``review_sha256``.

Each record's ``review_sha256`` is the fingerprint a module review decision is
bound to (A10). ``objective`` and ``body`` are always null (P3), so they are
not carried. Any problem raises ``LearnArtifactError``, never another error.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.part_iii.modules import modules_problems
from scripts.part_iii.source import (
    EXPECTED_SHA256,
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
    PROCESSED_DIR,
)

DERIVED_FROM_PATH = f"backend/data/processed/{OUTPUT_NAME}"


class LearnArtifactError(Exception):
    """The committed Learn module records are not usable; nothing is loaded or reviewed."""


@dataclass(frozen=True, slots=True)
class ExtractedModule:
    """One committed module record, after every check."""

    order_index: int
    title: str
    topic: str
    source_checksum: str
    heading_pdf_page: int
    heading_printed_page: int
    printed_articles: tuple[str, ...]
    article_numbers: tuple[str, ...]
    review_sha256: str


@dataclass(frozen=True, slots=True)
class LearnArtifact:
    """The checked module records, in printed order, and the fingerprints they rest on."""

    modules: tuple[ExtractedModule, ...]
    source_sha256: str
    jsonl_sha256: str
    derived_from_sha256: str

    def by_order(self) -> dict[int, ExtractedModule]:
        return {module.order_index: module for module in self.modules}


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise LearnArtifactError(f"{path.name} cannot be read") from None


def _entry(manifest: object, key: str) -> dict[str, Any]:
    entry = manifest.get(key) if isinstance(manifest, dict) else None
    if not isinstance(entry, dict):
        raise LearnArtifactError(f"the manifest has no {key} entry")
    return entry


def _field(entry: dict[str, Any], section: str, name: str) -> object:
    part = entry.get(section)
    return part.get(name) if isinstance(part, dict) else None


def _records(raw: bytes) -> list[dict[str, Any]]:
    if not raw.endswith(b"\n"):
        raise LearnArtifactError(f"{LEARN_OUTPUT_NAME} does not end with a newline")
    records: list[dict[str, Any]] = []
    for number, line in enumerate(raw.decode("utf-8", errors="strict").split("\n")[:-1], 1):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            raise LearnArtifactError(f"{LEARN_OUTPUT_NAME} line {number} is not JSON") from None
        if not isinstance(item, dict):
            raise LearnArtifactError(f"{LEARN_OUTPUT_NAME} line {number} is not a JSON object")
        records.append(item)
    return records


def _manifest_problems(
    entry: dict[str, Any],
    articles_entry: dict[str, Any],
    jsonl_sha256: str,
    articles_sha256: str,
    records: list[dict[str, Any]],
) -> list[str]:
    links = [item.get("article_numbers") for item in records]
    relations = sum(len(numbers) for numbers in links if isinstance(numbers, list))
    checks = (
        (
            _field(entry, "output", "sha256") == jsonl_sha256,
            "the module file does not match its manifest checksum",
        ),
        (
            _field(entry, "source", "sha256") == EXPECTED_SHA256,
            "the manifest names a source other than the approved PDF",
        ),
        (
            _field(entry, "derived_from", "path") == DERIVED_FROM_PATH,
            "derived_from does not name the committed Part III extraction",
        ),
        (
            _field(entry, "derived_from", "sha256") == articles_sha256,
            "derived_from does not match the committed Part III extraction",
        ),
        (
            _field(articles_entry, "output", "sha256") == articles_sha256,
            "the Part III extraction does not match its manifest checksum",
        ),
        (
            _field(entry, "output", "records") == len(records),
            "the manifest's record count is not the file's",
        ),
        (
            _field(entry, "output", "relations") == relations,
            "the manifest's relation count is not the file's",
        ),
    )
    return [problem for passed, problem in checks if not passed]


def _module(item: dict[str, Any]) -> ExtractedModule:
    heading = item["source_heading"]
    return ExtractedModule(
        order_index=item["order_index"],
        title=item["title"],
        topic=item["topic"],
        source_checksum=item["source_checksum"],
        heading_pdf_page=heading["pdf_page"],
        heading_printed_page=heading["printed_page"],
        printed_articles=tuple(heading["printed_articles"]),
        article_numbers=tuple(item["article_numbers"]),
        review_sha256=item["review_sha256"],
    )


def read_learn_artifact(directory: Path = PROCESSED_DIR) -> LearnArtifact:
    """The committed module records, or ``LearnArtifactError`` saying what does not match."""
    raw = _read(directory / LEARN_OUTPUT_NAME)
    articles = _read(directory / OUTPUT_NAME)
    try:
        manifest = json.loads(_read(directory / MANIFEST_NAME))
        records = _records(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise LearnArtifactError("the module file or the manifest is not UTF-8 JSON") from None
    jsonl_sha256 = hashlib.sha256(raw).hexdigest()
    articles_sha256 = hashlib.sha256(articles).hexdigest()
    entry = _entry(manifest, LEARN_MANIFEST_KEY)
    articles_entry = _entry(manifest, MANIFEST_KEY)
    if problems := _manifest_problems(
        entry, articles_entry, jsonl_sha256, articles_sha256, records
    ):
        raise LearnArtifactError("; ".join(problems))
    if problems := modules_problems(records):
        raise LearnArtifactError(f"the module records are not valid: {'; '.join(problems)}")
    return LearnArtifact(
        modules=tuple(_module(item) for item in records),
        source_sha256=EXPECTED_SHA256,
        jsonl_sha256=jsonl_sha256,
        derived_from_sha256=articles_sha256,
    )
