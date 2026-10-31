"""The committed Part III extraction, read and checked before any use (ADR 0012, A4, A5).

The loader, the review ledger, the review sheet and the stage 12 checks all
start here, and nothing proceeds unless the files are exactly what the
extraction wrote:

- the manifest's ``output.sha256`` is the SHA-256 of the JSONL bytes;
- the manifest's source fingerprint is the approved PDF's (A1);
- the records are the 30 expected numbers, in order, the omitted ones exactly
  31, 31D and 32A, and every record conforms (REQ-CNT-010).

Each record's ``text_sha256`` is the fingerprint a review decision is bound to
(OA17). The text is never altered after this point.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.part_iii.articles import EXPECTED_NUMBERS, EXPECTED_OMITTED
from scripts.part_iii.grammar import record_problems
from scripts.part_iii.source import (
    EXPECTED_SHA256,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
    PROCESSED_DIR,
)


class ArtifactError(Exception):
    """The committed extraction is not usable; nothing is loaded or reviewed."""


@dataclass(frozen=True, slots=True)
class ExtractedArticle:
    """One extracted record, as committed."""

    number: str
    title: str
    official_text: str
    omitted: bool
    # Derived as PDF page − 31 (ADR 0012), never read from the page; owner decision of 20 Oct
    # 2026: shown only as a labelled derived reference. Part V stores it as "derived_printed".
    printed_pages: tuple[int, int]
    pdf_pages: tuple[int, int]
    text_sha256: str


@dataclass(frozen=True, slots=True)
class Artifact:
    """The checked extraction: its records, by number, and the source fingerprint."""

    articles: tuple[ExtractedArticle, ...]
    source_sha256: str
    jsonl_sha256: str

    def by_number(self) -> dict[str, ExtractedArticle]:
        return {article.number: article for article in self.articles}


def _article(item: dict[str, Any]) -> ExtractedArticle:
    pages = item["source_pages"]
    return ExtractedArticle(
        number=item["number"],
        title=item["title"],
        official_text=item["official_text"],
        omitted=item["omitted"],
        # Part III records keep "printed"; Part V labels the same derived values honestly
        printed_pages=tuple(pages.get("printed") or pages["derived_printed"]),
        pdf_pages=(pages["pdf"][0], pages["pdf"][1]),
        text_sha256=item["text_sha256"],
    )


def read_artifact(directory: Path = PROCESSED_DIR) -> Artifact:
    """The committed extraction, or ``ArtifactError`` saying what does not match."""
    raw = (directory / OUTPUT_NAME).read_bytes()
    entry = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))[MANIFEST_KEY]
    digest = hashlib.sha256(raw).hexdigest()
    if entry["output"]["sha256"] != digest:
        raise ArtifactError("the extraction file does not match its manifest checksum")
    if entry["source"]["sha256"] != EXPECTED_SHA256:
        raise ArtifactError("the manifest names a source other than the approved PDF")
    items = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
    for item in items:
        if problems := record_problems(item):
            raise ArtifactError(f"record {item.get('number')}: {problems}")
    articles = tuple(_article(item) for item in items)
    if tuple(article.number for article in articles) != EXPECTED_NUMBERS:
        raise ArtifactError("the records are not the 30 expected Part III Articles")
    if {article.number for article in articles if article.omitted} != EXPECTED_OMITTED:
        raise ArtifactError("the omitted records are not 31, 31D and 32A")
    return Artifact(articles, entry["source"]["sha256"], digest)
