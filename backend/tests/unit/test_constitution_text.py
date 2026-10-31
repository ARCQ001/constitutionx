"""The committed whole-Constitution extraction — Learn (2026-10), ADR 0019.

CI cannot re-extract (the PDF is never committed), so these tests check what is committed:
one record per inventory entry, in printed order; every text in the REQ-CNT-010 form; the
reviewed Part III and Part V texts byte-identical; omissions carried with their evidence; the
markers whose note the source does not print exactly the confirmed set; and nothing left in
the exception queue unexplained. ``--verify`` against the approved PDF is run locally.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from scripts.constitution.corrections import (
    CONFIRMED_ORPHANS,
    ORPHAN_NOTE,
    SOURCE_GAPS,
)
from scripts.constitution.extract import EXCEPTIONS_NAME, MANIFEST_KEY, OUTPUT_NAME
from scripts.constitution.inventory import OUTPUT_NAME as INVENTORY_NAME
from scripts.part_iii.grammar import text_problems
from scripts.part_iii.pdf import EXPECTED_SHA256

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
STATUSES = {"complete", "omitted_as_published", "needs_visual_check", "source_defect"}


def _records() -> list[dict[str, Any]]:
    lines = (PROCESSED / OUTPUT_NAME).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _by_key() -> dict[str, dict[str, Any]]:
    return {r["key"]: r for r in _records()}


def _reviewed(name: str) -> list[dict[str, Any]]:
    lines = (PROCESSED / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_one_record_per_inventory_entry_in_printed_order() -> None:
    inventory = json.loads((PROCESSED / INVENTORY_NAME).read_text(encoding="utf-8"))
    assert [r["key"] for r in _records()] == [e["key"] for e in inventory["entries"]]


def test_manifest_describes_this_file() -> None:
    manifest = json.loads((PROCESSED / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest[MANIFEST_KEY]
    data = (PROCESSED / OUTPUT_NAME).read_bytes()
    assert entry["sha256"] == hashlib.sha256(data).hexdigest()
    assert entry["source"]["sha256"] == EXPECTED_SHA256
    assert entry["records"] == len(_records())
    exceptions = (PROCESSED / EXCEPTIONS_NAME).read_bytes()
    assert entry["exceptions_sha256"] == hashlib.sha256(exceptions).hexdigest()


def test_every_text_has_the_official_form_and_its_hash() -> None:
    for record in _records():
        text = record["official_text"]
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == record["text_sha256"]
        if text:
            assert text_problems(text) == [], record["key"]


def test_the_part_iii_and_part_v_records_are_byte_identical() -> None:
    """Part III is reviewed (ledger); Part V awaits owner decision A. Both must agree exactly."""
    by_number = {r["number"]: r for r in _records() if r["kind"] == "article"}
    for name in ("part_iii_articles.jsonl", "part_v_executive_articles.jsonl"):
        for committed in _reviewed(name):
            ours = by_number[committed["number"]]
            assert ours["title"] == committed["title"], committed["number"]
            assert ours["official_text"] == committed["official_text"], committed["number"]
            assert ours["text_sha256"] == committed["text_sha256"], committed["number"]


def test_part_v_records_are_placed_in_part_v_with_labelled_derived_pages() -> None:
    for record in _reviewed("part_v_executive_articles.jsonl"):
        assert (record["part"], record["chapter"]) == ("V", "I")
        assert set(record["source_pages"]) == {"pdf", "derived_printed"}
        pdf, derived = record["source_pages"]["pdf"], record["source_pages"]["derived_printed"]
        assert derived == [pdf[0] - 31, pdf[-1] - 31]  # labelled, never presented as printed


def test_a_recorded_source_gap_is_kept_as_printed() -> None:
    by_key = {r["key"]: r for r in _records()}
    assert set(SOURCE_GAPS) <= set(by_key)
    text = by_key["article:320"]["official_text"]
    assert "or the State Public Service\n(a) on all matters" in text


def test_every_article_with_text_opens_with_its_own_number() -> None:
    # a heading set in italics opens with the italic mark (Article 278, as printed)
    opening = re.compile(r"^(?:\[\^\d+\])*_?[*\[]*(\d{1,3}(?: ?-?[A-Z]){0,3})\.")
    for record in _records():
        if record["kind"] != "article" or not record["official_text"]:
            continue
        match = opening.match(record["official_text"])
        assert match, record["key"]
        assert re.sub(r"[ -]", "", match.group(1)) == record["number"], record["key"]


def test_special_identifiers_are_distinct_records() -> None:
    by_key = _by_key()
    for key in ("article:21", "article:21A", "article:243I", "article:243ZI", "article:371I"):
        assert key in by_key
    assert by_key["article:21"]["official_text"] != by_key["article:21A"]["official_text"]


def test_statuses_and_omissions() -> None:
    for record in _records():
        assert record["extraction_status"] in STATUSES, record["key"]
        omitted = record["legal_status"] == "omitted"
        assert (record["extraction_status"] == "omitted_as_published") == omitted, record["key"]
        if record["extraction_status"] == "needs_visual_check":
            assert record["visual_check"], record["key"]
    article_238 = _by_key()["article:238"]
    assert article_238["official_text"] == ""
    assert "Seventh Amendment" in article_238["omission_evidence"]["note"]


def test_orphan_markers_are_exactly_the_confirmed_ones() -> None:
    found = {(p, label) for r in _records() for p, label in r["orphan_markers"]}
    assert found == set(CONFIRMED_ORPHANS)
    marker = ORPHAN_NOTE.split("{")[0]
    with_note = {r["key"] for r in _records() if marker in r["official_text"]}
    assert with_note == {r["key"] for r in _records() if r["orphan_markers"]}


def test_a_two_asterisk_marker_points_to_its_own_note() -> None:
    # PDF 395 prints "Ashokabari**" as a Symbol asterisk and a plain one (page image checked)
    record = _by_key()["appendix:I"]
    body, _, notes = record["official_text"].partition("\n---\n")
    assert "as Ashokabari[^3])" in body and "Ashokabari[^2]" not in body
    assert "[^3]: Corrected _vide_ 152nd (56th)" in notes
    assert record["unanchored_notes"] == []


def test_the_exception_queue_and_unused_notes_are_empty() -> None:
    report = json.loads((PROCESSED / EXCEPTIONS_NAME).read_text(encoding="utf-8"))
    assert report["exceptions"] == []
    assert report["unused_notes"] == []


def test_no_running_head_or_folio_entered_any_text() -> None:
    head = re.compile(r"\d{1,3} THE CONSTITUTION OF INDIA")
    for record in _records():
        assert not head.search(record["official_text"]), record["key"]


def test_pages_are_pdf_pages_and_printed_numbers_only_where_printed() -> None:
    inventory = json.loads((PROCESSED / INVENTORY_NAME).read_text(encoding="utf-8"))
    printed = inventory["printed_page_numbers"]
    for record in _records():
        first, last = record["source_pages"]["pdf"]
        assert 32 <= first <= last <= inventory["source"]["pdf_pages"], record["key"]
        for page, number in record["source_pages"]["printed_on_page"].items():
            assert printed[page] == number
