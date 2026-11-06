"""The committed Part V (Chapter I) extraction, checked, and the combined Part III + V corpus.

``read_part_v_artifact`` refuses unless the file matches its manifest checksum, the manifest
names the approved PDF, every record meets the record grammar, and the Articles are exactly
the ones ``scripts.part_v.extract`` cuts. ``combined_corpus`` is what content tooling checks
quotes and pages against when a draft cites both Parts. Being in this corpus is **not** being
verified: Part V Articles are review material until they are loaded and reviewed.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from scripts.part_iii.artifact import (
    Artifact,
    ArtifactError,
    ExtractedArticle,
    _article,
    read_artifact,
)
from scripts.part_iii.grammar import record_problems
from scripts.part_iii.source import EXPECTED_SHA256, MANIFEST_NAME, PROCESSED_DIR
from scripts.part_v.extract import EXPECTED_NUMBERS, MANIFEST_KEY, OUTPUT_NAME


def read_part_v_artifact(directory: Path = PROCESSED_DIR) -> Artifact:
    try:
        raw = (directory / OUTPUT_NAME).read_bytes()
        entry = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))[MANIFEST_KEY]
    except (OSError, KeyError, ValueError):
        raise ArtifactError("the Part V extraction or its manifest entry is missing") from None
    digest = hashlib.sha256(raw).hexdigest()
    if entry["output"]["sha256"] != digest:
        raise ArtifactError("the Part V file does not match its manifest checksum")
    if entry["source"]["sha256"] != EXPECTED_SHA256:
        raise ArtifactError("the Part V manifest names a source other than the approved PDF")
    items = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
    for item in items:
        if problems := record_problems(item, part="V", chapter="I"):
            raise ArtifactError(f"Part V record {item.get('number')}: {problems}")
    articles = tuple(_article(item) for item in items)
    if tuple(a.number for a in articles) != EXPECTED_NUMBERS:
        raise ArtifactError("the Part V records are not the expected Articles")
    return Artifact(articles, entry["source"]["sha256"], digest)


def combined_corpus(directory: Path = PROCESSED_DIR) -> Artifact:
    """Part III and Part V (Chapter I) Articles together; numbers do not overlap."""
    part_iii, part_v = read_artifact(directory), read_part_v_artifact(directory)
    if {a.number for a in part_iii.articles} & {a.number for a in part_v.articles}:
        raise ArtifactError("an Article number appears in both Parts")
    joined = hashlib.sha256(f"{part_iii.jsonl_sha256}:{part_v.jsonl_sha256}".encode()).hexdigest()
    return Artifact(part_iii.articles + part_v.articles, EXPECTED_SHA256, joined)


def _words(official_text: str) -> str:
    """The printed words of a whole-Constitution record: footnote markers, the notes after
    ``---``, editorial insertion brackets and italic underscores removed, so a quote is
    checked against the words themselves."""
    body = official_text.split("\n---\n", 1)[0]
    body = re.sub(r"\[\^\d+\]", "", body)
    return body.replace("[", "").replace("]", "").replace("_", "")


def whole_corpus(directory: Path = PROCESSED_DIR) -> Artifact:
    """Every approved Article (owner approvals of 31 Oct 2026). Part III and Part V (Chapter I)
    records are exactly those of ``combined_corpus``, so fingerprints of content citing them do
    not change; every other Article comes from the approved whole-Constitution corpus."""
    from scripts.constitution.load import read_corpus

    base = combined_corpus(directory)
    known = {a.number for a in base.articles}
    corpus = read_corpus(directory)
    extra: list[ExtractedArticle] = []
    for record in corpus.records:
        if record["kind"] != "article" or record["number"] in known:
            continue
        pdf = record["source_pages"]["pdf"]
        printed = sorted(record["source_pages"].get("printed_on_page", {}).values())
        extra.append(
            ExtractedArticle(
                number=record["number"],
                title=record.get("title") or "",
                official_text=_words(record["official_text"]),
                omitted=record.get("legal_status") == "omitted",
                printed_pages=(printed[0], printed[-1]) if printed else (pdf[0] - 31, pdf[1] - 31),
                pdf_pages=(pdf[0], pdf[1]),
                text_sha256=record["text_sha256"],
            )
        )
    texts = ":".join(a.text_sha256 for a in extra)
    joined = hashlib.sha256(f"{base.jsonl_sha256}:{texts}".encode()).hexdigest()
    return Artifact(base.articles + tuple(extra), EXPECTED_SHA256, joined)
