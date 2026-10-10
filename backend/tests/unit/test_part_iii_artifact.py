"""The committed Part III extraction file — REQ-CNT-010, REQ-ING-005, REQ-ING-008;
ADR 0012 (A1, A2, A4, A5).

CI cannot re-extract (the PDF is never committed), so these tests check what is
committed: exactly the 30 expected records in order, the three omitted ones,
every text in the REQ-CNT-010 form, canonical deterministic serialisation, and
a manifest whose checksums describe this very file. ``--verify`` against the
approved PDF is run locally and its output kept in the Phase 5 evidence.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.part_iii.articles import EXPECTED_NUMBERS, EXPECTED_OMITTED
from scripts.part_iii.grammar import record_problems
from scripts.part_iii.pdf import EXPECTED_SHA256
from scripts.part_iii.pipeline import MANIFEST_KEY, MANIFEST_NAME, OUTPUT_NAME

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
JSONL = PROCESSED / OUTPUT_NAME


def _records() -> list[dict[str, Any]]:
    return [json.loads(line) for line in JSONL.read_text(encoding="utf-8").splitlines()]


def _entry() -> dict[str, Any]:
    entry: dict[str, Any] = json.loads((PROCESSED / MANIFEST_NAME).read_text(encoding="utf-8"))[
        MANIFEST_KEY
    ]
    return entry


def test_exactly_the_30_part_iii_records_in_order() -> None:
    assert tuple(item["number"] for item in _records()) == EXPECTED_NUMBERS


def test_every_record_conforms() -> None:
    problems = {item["number"]: record_problems(item) for item in _records()}

    assert {number: found for number, found in problems.items() if found} == {}


def test_the_omitted_articles_are_marked_and_titled_from_the_contents() -> None:
    omitted = {item["number"]: item for item in _records() if item["omitted"]}

    assert set(omitted) == EXPECTED_OMITTED
    for item in omitted.values():
        assert item["title"].endswith("—Omitted.")
        assert "—Omitted by the Constitution" in item["official_text"].split("\n")[0]
    in_force = [item for item in _records() if not item["omitted"]]
    assert all(not item["title"].endswith((".", "—")) for item in in_force)


def test_records_come_from_part_iii_pages_only() -> None:
    for item in _records():
        pdf, printed = item["source_pages"]["pdf"], item["source_pages"]["printed"]
        assert 37 <= pdf[0] <= pdf[1] <= 51
        assert printed == [pdf[0] - 31, pdf[1] - 31]
        assert (item["part"], item["chapter"]) == ("III", None)


def test_the_file_is_canonical_and_its_manifest_describes_it() -> None:
    raw = JSONL.read_bytes()
    canonical = [
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for item in _records()
    ]
    entry = _entry()

    assert raw == ("\n".join(canonical) + "\n").encode("utf-8")
    assert entry["output"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert entry["output"]["numbers"] == list(EXPECTED_NUMBERS)
    assert entry["output"]["omitted"] == sorted(EXPECTED_OMITTED, key=EXPECTED_NUMBERS.index)
    assert entry["source"]["sha256"] == EXPECTED_SHA256
    assert entry["source"]["part_iii_pdf_pages"] == [37, 51]


def test_nothing_is_marked_verified() -> None:
    """Extraction never verifies (A5, OA16): no record carries a review state."""
    assert all("verification_status" not in item for item in _records())
    assert _entry()["output"]["verification"].startswith("none")
