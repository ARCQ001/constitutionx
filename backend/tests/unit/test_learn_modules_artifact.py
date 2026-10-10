"""The committed Learn module records — REQ-ING-008, REQ-CNT-003; ADR 0013 (A1–A4, A7–A10, P1).

CI cannot re-extract (the PDF is never committed), so these tests check what is
committed against ADR 0013's tables, written out here rather than taken from
the extractor's constants: exactly eight modules in printed order, their
titles as printed, every printed Article (31D and 32A included) and the 27
linked ones (31, 31D and 32A left out), their pages, empty objective and body,
the approved source pinned literally, each record's fingerprint recomputed
independently, canonical deterministic serialisation, and a manifest whose
checksums describe these very files. ``--verify`` against the approved PDF is
run locally.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.modules import MODULE_FIELDS, module_problems, modules_problems
from scripts.part_iii.pipeline import (
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
)
from scripts.part_iii.source import SOURCE_ROW

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
JSONL = PROCESSED / LEARN_OUTPUT_NAME

#: The approved PDF (ADR 0012, A1) as ``content_source.checksum`` holds it, written out in full.
APPROVED_SOURCE_CHECKSUM = "sha256:4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b"

#: ADR 0013's source findings and relations tables: order, title as printed, every Article
#: printed under the heading, the linked ones, and the heading's PDF and printed page.
ADR_0013_MODULES: tuple[tuple[int, str, list[str], list[str], int, int], ...] = (
    (1, "General", ["12", "13"], ["12", "13"], 37, 6),
    (2, "Right to Equality", ["14", "15", "16", "17", "18"], ["14", "15", "16", "17", "18"], 37, 6),
    (
        3,
        "Right to Freedom",
        ["19", "20", "21", "21A", "22"],
        ["19", "20", "21", "21A", "22"],
        40,
        9,
    ),
    (4, "Right against Exploitation", ["23", "24"], ["23", "24"], 45, 14),
    (5, "Right to Freedom of Religion", ["25", "26", "27", "28"], ["25", "26", "27", "28"], 45, 14),
    (6, "Cultural and Educational Rights", ["29", "30"], ["29", "30"], 46, 15),
    (7, "[Saving of Certain Laws]", ["31A", "31B", "31C", "31D"], ["31A", "31B", "31C"], 47, 16),
    (
        8,
        "Right to Constitutional Remedies",
        ["32", "32A", "33", "34", "35"],
        ["32", "33", "34", "35"],
        50,
        19,
    ),
)
NOT_LINKED = ["31", "31D", "32A"]


def _records() -> list[dict[str, Any]]:
    return [json.loads(line) for line in JSONL.read_text(encoding="utf-8").splitlines()]


def _manifest() -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((PROCESSED / MANIFEST_NAME).read_text(encoding="utf-8"))
    return manifest


def _sha(record: dict[str, Any]) -> str:
    """The fingerprint, computed here, not by the extractor: canonical JSON without itself."""
    content = {key: value for key, value in record.items() if key != "review_sha256"}
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _refit(record: dict[str, Any]) -> dict[str, Any]:
    return {**record, "review_sha256": _sha(record)}


def _view(record: dict[str, Any]) -> tuple[object, ...]:
    heading = record["source_heading"]
    return (
        record["order_index"],
        record["title"],
        heading["printed_articles"],
        record["article_numbers"],
        heading["pdf_page"],
        heading["printed_page"],
    )


def _matches_adr_0013(records: list[dict[str, Any]]) -> bool:
    """Exactly the eight rows of ADR 0013, with every integer a true integer."""
    integers = all(
        type(value) is int
        for item in records
        for value in (
            item["order_index"],
            item["source_heading"]["pdf_page"],
            item["source_heading"]["printed_page"],
        )
    )
    return integers and [_view(item) for item in records] == list(ADR_0013_MODULES)


def test_exactly_the_eight_modules_with_their_printed_headings_and_links() -> None:
    records = _records()

    assert _matches_adr_0013(records)
    assert [item["order_index"] for item in records] == list(range(1, 9))
    assert all(type(item["order_index"]) is int for item in records)  # never True or 1.0
    assert records[6]["title"] == "[Saving of Certain Laws]"  # brackets kept (A2)


def test_27_relations_and_never_31_31d_or_32a() -> None:
    linked = [number for item in _records() for number in item["article_numbers"]]

    assert len(linked) == 27 and len(set(linked)) == 27
    assert not set(linked) & set(NOT_LINKED)
    assert all(type(number) is str for number in linked)
    assert _manifest()[LEARN_MANIFEST_KEY]["output"]["not_linked"] == NOT_LINKED


def test_31d_and_32a_are_printed_but_not_linked_and_31_is_unmapped() -> None:
    by_title = {item["title"]: item for item in _records()}

    for title, omitted in (("[Saving of Certain Laws]", "31D"), (ADR_0013_MODULES[7][1], "32A")):
        assert omitted in by_title[title]["source_heading"]["printed_articles"]
        assert omitted not in by_title[title]["article_numbers"]
    assert _manifest()[LEARN_MANIFEST_KEY]["unmapped_headings"] == [
        {
            "heading": "* * * *",
            "pdf_page": 47,
            "printed_page": 16,
            "articles": ["31"],
            "reason": "omitted sub-heading, no title: no module (ADR 0013, A1)",
        }
    ]


def test_every_linked_article_is_a_committed_in_force_part_iii_record() -> None:
    articles = {
        item["number"]: item
        for item in map(json.loads, (PROCESSED / OUTPUT_NAME).read_text("utf-8").splitlines())
    }

    for module in _records():
        for number in module["article_numbers"]:
            assert number in articles and articles[number]["omitted"] is False
        for number in module["source_heading"]["printed_articles"]:
            assert number in articles
    assert sorted(number for number, item in articles.items() if item["omitted"]) == NOT_LINKED


def test_every_fingerprint_recomputed_independently() -> None:
    """A10: each committed review_sha256 is SHA-256 of the canonical record without itself."""
    for item in _records():
        assert item["review_sha256"] == _sha(item), item["order_index"]


def test_fields_topic_source_and_empty_text() -> None:
    for item in _records():
        assert set(item) == MODULE_FIELDS
        assert item["topic"] == "Fundamental Rights"
        assert item["objective"] is None and item["body"] is None
        assert item["source_checksum"] == APPROVED_SOURCE_CHECKSUM
        assert item["title"] == item["source_heading"]["text"]
    assert modules_problems(_records()) == []


def test_the_source_checksum_is_the_approved_pdf_as_content_source_holds_it() -> None:
    """P1: the literal approved checksum, in the ``content_source.checksum`` form."""
    assert SOURCE_ROW["checksum"] == APPROVED_SOURCE_CHECKSUM
    assert {item["source_checksum"] for item in _records()} == {APPROVED_SOURCE_CHECKSUM}
    assert (
        _manifest()[LEARN_MANIFEST_KEY]["source"]["sha256"]
        == APPROVED_SOURCE_CHECKSUM.split(":")[1]
    )


def test_the_file_is_canonical_and_its_manifest_describes_it() -> None:
    raw = JSONL.read_bytes()
    canonical = [
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for item in _records()
    ]
    manifest = _manifest()
    entry = manifest[LEARN_MANIFEST_KEY]
    articles_sha = hashlib.sha256((PROCESSED / OUTPUT_NAME).read_bytes()).hexdigest()

    assert raw == ("\n".join(canonical) + "\n").encode("utf-8")
    assert entry["output"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert entry["output"]["records"] == 8 and entry["output"]["relations"] == 27
    assert entry["output"]["titles"] == [row[1] for row in ADR_0013_MODULES]
    assert entry["source"] == manifest[MANIFEST_KEY]["source"]
    assert entry["derived_from"]["sha256"] == articles_sha
    assert manifest[MANIFEST_KEY]["output"]["sha256"] == articles_sha


def test_the_manifest_entry_follows_the_part_iii_conventions() -> None:
    manifest = _manifest()
    learn, part_iii = manifest[LEARN_MANIFEST_KEY], manifest[MANIFEST_KEY]

    assert set(learn) == {"source", "extractor", "derived_from", "output", "unmapped_headings"}
    assert learn["extractor"]["command"] == part_iii["extractor"]["command"]
    for key in ("pdfminer.six", "laparams"):
        assert learn["extractor"][key] == part_iii["extractor"][key]
    assert learn["extractor"]["version"] == "1"
    assert set(learn["output"]) == {
        "path",
        "sha256",
        "records",
        "titles",
        "relations",
        "not_linked",
        "verification",
    }


Records = list[dict[str, Any]]


def _replace(records: Records, index: int, record: dict[str, Any]) -> Records:
    return [*records[:index], _refit(record), *records[index + 1 :]]


def _heading(record: dict[str, Any], **changes: object) -> dict[str, Any]:
    return {**record, "source_heading": {**record["source_heading"], **changes}}


ALTERED_SETS: dict[str, Callable[[Records], Records]] = {
    "modules 1 and 2 swapped": lambda r: [r[1], r[0], *r[2:]],
    "module 8 duplicated": lambda r: [*r, r[7]],
    "module 8 missing": lambda r: r[:7],
    "module 1 renamed": lambda r: _replace(r, 0, {**r[0], "title": "Generals"}),
    "an extra Article linked": lambda r: _replace(
        r, 0, {**r[0], "article_numbers": ["12", "13", "14"]}
    ),
    "Article links reordered": lambda r: _replace(
        r, 1, {**r[1], "article_numbers": ["15", "14", "16", "17", "18"]}
    ),
    "31D linked": lambda r: _replace(
        r, 6, {**r[6], "article_numbers": ["31A", "31B", "31C", "31D"]}
    ),
    "32A linked": lambda r: _replace(
        r, 7, {**r[7], "article_numbers": ["32", "32A", "33", "34", "35"]}
    ),
    "31 printed and linked under module 7": lambda r: _replace(
        r,
        6,
        {
            **_heading(r[6], printed_articles=["31", "31A", "31B", "31C", "31D"]),
            "article_numbers": ["31", "31A", "31B", "31C"],
        },
    ),
    "31D dropped from the printed list": lambda r: _replace(
        r, 6, _heading(r[6], printed_articles=["31A", "31B", "31C"])
    ),
    "Article numbers as integers": lambda r: _replace(
        r, 0, {**_heading(r[0], printed_articles=[12, 13]), "article_numbers": [12, 13]}
    ),
    "order_index True": lambda r: _replace(r, 0, {**r[0], "order_index": True}),
    "order_index 1.0": lambda r: _replace(r, 0, {**r[0], "order_index": 1.0}),
    "impossible page pair 0 / -31": lambda r: _replace(
        r, 0, _heading(r[0], pdf_page=0, printed_page=-31)
    ),
    "wrong but consistent page 38 / 7": lambda r: _replace(
        r, 0, _heading(r[0], pdf_page=38, printed_page=7)
    ),
    "page as text": lambda r: _replace(r, 0, _heading(r[0], pdf_page="37")),
}


@pytest.mark.parametrize("name", sorted(ALTERED_SETS))
def test_an_altered_set_is_refused_by_the_checks_and_by_adr_0013(name: str) -> None:
    """Every alteration, with its fingerprint recomputed to match, is still refused."""
    altered = ALTERED_SETS[name](_records())

    assert modules_problems(altered) != []
    assert not _matches_adr_0013(altered)


def test_an_altered_record_fails_its_fingerprint() -> None:
    records = _records()
    for altered in (
        {**records[6], "title": "Saving of Certain Laws"},
        {**records[6], "article_numbers": ["31A", "31B", "31C", "31D"]},
        {**records[0], "article_numbers": ["13", "12"]},
        {**records[0], "source_checksum": "sha256:" + "0" * 64},
    ):
        assert "review_sha256 does not match" in module_problems(altered)
        assert altered["review_sha256"] != _sha(altered)


def test_nothing_is_marked_verified() -> None:
    """Extraction never verifies (ADR 0013, A9): no record carries a review state."""
    assert all("verification_status" not in item and "reviewer" not in item for item in _records())
    assert _manifest()[LEARN_MANIFEST_KEY]["output"]["verification"].startswith("none")
