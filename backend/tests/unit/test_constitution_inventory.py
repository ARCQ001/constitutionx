"""The committed Constitution inventory — Learn (2026-10).

CI cannot rebuild it (the PDF is never committed), so these tests check the committed file:
it describes the approved PDF, every key is unique, Articles keep the printed order (21 before
21A before 22; 243Z before 243ZA), its counts are derived from its own entries, every Article
with printed text is located in the body, everything unlocated is omitted, the contents and the
body agree on every omission, printed page numbers appear only where the PDF prints one, and
the manifest checksum describes this very file. ``--check`` against the PDF is run locally.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.constitution.inventory import MANIFEST_KEY, OUTPUT_NAME
from scripts.part_iii.pdf import EXPECTED_SHA256

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
PATH = PROCESSED / OUTPUT_NAME


def _inventory() -> dict[str, Any]:
    inventory: dict[str, Any] = json.loads(PATH.read_text(encoding="utf-8"))
    return inventory


def _article_key(ident: str) -> tuple[int, str]:
    """Numeric prefix, then the suffix as text: 239A < 239AA < 239AB < 239B, as printed."""
    m = re.fullmatch(r"(\d{1,3})([A-Z]{0,3})", ident)
    assert m, ident
    return int(m.group(1)), m.group(2)


def test_source_is_the_approved_pdf() -> None:
    source = _inventory()["source"]
    assert source["sha256"] == EXPECTED_SHA256
    assert source["version"] == "2026-05-01"


def test_keys_unique_and_order_contiguous() -> None:
    entries = _inventory()["entries"]
    keys = [e["key"] for e in entries]
    assert len(keys) == len(set(keys))
    assert [e["order"] for e in entries] == list(range(1, len(entries) + 1))
    assert entries[0]["key"] == "preamble"


def test_articles_in_printed_order_with_suffixes() -> None:
    idents = [e["ident"] for e in _inventory()["entries"] if e["kind"] == "article"]
    assert idents == sorted(idents, key=_article_key)
    pairs = (("21", "21A"), ("21A", "22"), ("239A", "239AA"), ("239AB", "239B"), ("243Z", "243ZA"))
    for before, after in pairs:
        assert idents.index(before) + 1 == idents.index(after)


def test_counts_are_derived_from_entries() -> None:
    inventory = _inventory()
    entries = inventory["entries"]
    assert inventory["counts"]["by_kind"] == dict(
        sorted(Counter(e["kind"] for e in entries).items())
    )
    omitted = Counter(e["kind"] for e in entries if e["legal_status"] == "omitted")
    assert inventory["counts"]["omitted_by_kind"] == dict(sorted(omitted.items()))


def test_every_article_with_text_is_located_and_unlocated_are_omitted() -> None:
    inventory = _inventory()
    for entry in inventory["entries"]:
        if entry["body"] is None:
            assert entry["legal_status"] == "omitted", entry["key"]
            assert entry.get("notes"), entry["key"]
        elif entry["kind"] == "article":
            assert entry["body"]["located_by"] == "heading", entry["key"]
    assert inventory["reconciliation"]["body_headings_not_in_contents"] == []
    assert inventory["reconciliation"]["duplicate_keys"] == []


def test_contents_and_body_agree_on_every_omission() -> None:
    inventory = _inventory()
    assert inventory["reconciliation"]["omission_conflicts"] == []
    for entry in inventory["entries"]:
        if entry["kind"] == "article" and entry["body"] is not None:
            assert entry["body_says_omitted"] == (entry["legal_status"] == "omitted"), entry["key"]


def test_legal_status_has_only_source_values() -> None:
    statuses = {e["legal_status"] for e in _inventory()["entries"]}
    assert statuses <= {"omitted", "text_printed"}
    assert all("review" not in key for e in _inventory()["entries"] for key in e)


def test_spans_and_printed_pages() -> None:
    inventory = _inventory()
    printed = inventory["printed_page_numbers"]
    first_body = inventory["source"]["body_first_pdf_page"]
    last = inventory["source"]["pdf_pages"]
    for entry in inventory["entries"]:
        body = entry["body"]
        if body is None:
            continue
        assert first_body <= body["pdf_page"] <= body["end_pdf_page"] <= last, entry["key"]
        for page, number in entry["printed_pages"].items():
            assert printed[page] == number
            assert body["pdf_page"] <= int(page) <= body["end_pdf_page"]


def test_located_by_title_carries_a_note_for_structure() -> None:
    for entry in _inventory()["entries"]:
        body = entry["body"]
        if body and body["located_by"] == "title" and entry["kind"] in ("part", "schedule"):
            assert entry.get("notes"), entry["key"]


def test_manifest_describes_this_file() -> None:
    manifest = json.loads((PROCESSED / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest[MANIFEST_KEY]
    assert entry["sha256"] == hashlib.sha256(PATH.read_bytes()).hexdigest()
    assert entry["source"]["sha256"] == EXPECTED_SHA256
    assert entry["counts"] == _inventory()["counts"]
