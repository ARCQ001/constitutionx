"""Reading the committed Learn module records — ADR 0013 (P1, P4, A1–A10; addendum R5).

The reader is the gate every later step passes through, so it must accept the
committed files exactly and refuse anything else with ``LearnArtifactError``.
Each test works on a copy of the committed files in a temporary directory; the
committed files are never touched. No database is used.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.learn_artifact import (
    ExtractedModule,
    LearnArtifactError,
    read_learn_artifact,
)
from scripts.part_iii.source import (
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    MANIFEST_NAME,
    OUTPUT_NAME,
    PROCESSED_DIR,
)

APPROVED_SOURCE_SHA256 = "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b"


def _copy(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    for name in (LEARN_OUTPUT_NAME, OUTPUT_NAME, MANIFEST_NAME):
        shutil.copyfile(PROCESSED_DIR / name, tmp_path / name)
    return tmp_path


def _records(directory: Path) -> list[dict[str, Any]]:
    lines = (directory / LEARN_OUTPUT_NAME).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _manifest(directory: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((directory / MANIFEST_NAME).read_text("utf-8"))
    return manifest


def _write_manifest(directory: Path, manifest: dict[str, Any]) -> None:
    text = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    (directory / MANIFEST_NAME).write_text(text, encoding="utf-8")


def _sha(record: dict[str, Any]) -> str:
    content = {key: value for key, value in record.items() if key != "review_sha256"}
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _rewrite(directory: Path, records: list[dict[str, Any]], *, refit: bool = True) -> None:
    """Write ``records`` canonically and make the manifest describe them, so that only the
    record checks can refuse them; ``refit`` recomputes each review fingerprint first."""
    if refit:
        records = [{**item, "review_sha256": _sha(item)} for item in records]
    lines = [
        json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for item in records
    ]
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    (directory / LEARN_OUTPUT_NAME).write_bytes(raw)
    manifest = _manifest(directory)
    output = manifest[LEARN_MANIFEST_KEY]["output"]
    output["sha256"] = hashlib.sha256(raw).hexdigest()
    output["records"] = len(records)
    output["relations"] = sum(
        len(item["article_numbers"])
        for item in records
        if isinstance(item["article_numbers"], list)
    )
    _write_manifest(directory, manifest)


def _refused(directory: Path, match: str) -> None:
    with pytest.raises(LearnArtifactError, match=match):
        read_learn_artifact(directory)


def test_the_committed_records_are_read_as_eight_frozen_modules() -> None:
    artifact = read_learn_artifact()

    assert [module.order_index for module in artifact.modules] == list(range(1, 9))
    seventh = artifact.by_order()[7]
    assert seventh == ExtractedModule(
        order_index=7,
        title="[Saving of Certain Laws]",
        topic="Fundamental Rights",
        source_checksum=f"sha256:{APPROVED_SOURCE_SHA256}",
        heading_pdf_page=47,
        heading_printed_page=16,
        printed_articles=("31A", "31B", "31C", "31D"),
        article_numbers=("31A", "31B", "31C"),
        review_sha256=seventh.review_sha256,
    )
    assert artifact.by_order()[8].printed_articles == ("32", "32A", "33", "34", "35")
    assert artifact.by_order()[8].article_numbers == ("32", "33", "34", "35")
    assert sum(len(module.article_numbers) for module in artifact.modules) == 27
    with pytest.raises(dataclasses.FrozenInstanceError):
        seventh.title = "changed"  # type: ignore[misc]


def test_the_fingerprints_it_returns_are_the_committed_files() -> None:
    artifact = read_learn_artifact()
    raw = (PROCESSED_DIR / LEARN_OUTPUT_NAME).read_bytes()
    entry = _manifest(PROCESSED_DIR)[LEARN_MANIFEST_KEY]

    assert artifact.source_sha256 == APPROVED_SOURCE_SHA256
    assert artifact.jsonl_sha256 == hashlib.sha256(raw).hexdigest() == entry["output"]["sha256"]
    assert artifact.derived_from_sha256 == entry["derived_from"]["sha256"]
    for module, record in zip(artifact.modules, _records(PROCESSED_DIR), strict=True):
        assert module.review_sha256 == record["review_sha256"] == _sha(record)


def test_an_unchanged_copy_is_accepted(tmp_path: Path) -> None:
    assert read_learn_artifact(_copy(tmp_path)) == read_learn_artifact()


# --- Files and manifest -------------------------------------------------------------------


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    for name in (LEARN_OUTPUT_NAME, OUTPUT_NAME, MANIFEST_NAME):
        directory = _copy(tmp_path / name.replace(".", "_"))
        (directory / name).unlink()
        _refused(directory, "cannot be read")


def test_a_changed_byte_fails_the_manifest_checksum(tmp_path: Path) -> None:
    directory = _copy(tmp_path)
    raw = (directory / LEARN_OUTPUT_NAME).read_bytes()
    (directory / LEARN_OUTPUT_NAME).write_bytes(raw.replace(b'"General"', b'"Generol"', 1))

    _refused(directory, "does not match its manifest checksum")


def test_malformed_lines_are_refused_by_line_number(tmp_path: Path) -> None:
    directory = _copy(tmp_path)
    raw = (directory / LEARN_OUTPUT_NAME).read_bytes()

    (directory / LEARN_OUTPUT_NAME).write_bytes(raw + b"{not json\n")
    _refused(directory, "line 9 is not JSON")
    (directory / LEARN_OUTPUT_NAME).write_bytes(raw + b'["a list"]\n')
    _refused(directory, "line 9 is not a JSON object")
    (directory / LEARN_OUTPUT_NAME).write_bytes(raw.rstrip(b"\n"))
    _refused(directory, "does not end with a newline")
    (directory / LEARN_OUTPUT_NAME).write_bytes(b"\xff\xfe" + raw)
    _refused(directory, "not UTF-8 JSON")


@pytest.mark.parametrize(
    ("section", "name", "value", "match"),
    [
        ("source", "sha256", "0" * 64, "a source other than the approved PDF"),
        ("derived_from", "sha256", "0" * 64, "derived_from does not match"),
        (
            "derived_from",
            "path",
            "backend/data/processed/other.jsonl",
            "derived_from does not name",
        ),
        ("output", "records", 9, "record count is not the file's"),
        ("output", "relations", 28, "relation count is not the file's"),
    ],
)
def test_a_manifest_that_does_not_describe_the_files_is_refused(
    tmp_path: Path, section: str, name: str, value: object, match: str
) -> None:
    directory = _copy(tmp_path)
    manifest = _manifest(directory)
    manifest[LEARN_MANIFEST_KEY][section][name] = value
    _write_manifest(directory, manifest)

    _refused(directory, match)


def test_a_changed_part_iii_extraction_breaks_the_provenance(tmp_path: Path) -> None:
    directory = _copy(tmp_path)
    articles = (directory / OUTPUT_NAME).read_bytes()
    (directory / OUTPUT_NAME).write_bytes(articles + b"\n")

    _refused(directory, "derived_from does not match the committed Part III extraction")


def test_a_manifest_without_the_entries_is_refused(tmp_path: Path) -> None:
    for key in (LEARN_MANIFEST_KEY, MANIFEST_KEY):
        directory = _copy(tmp_path / key)
        manifest = _manifest(directory)
        del manifest[key]
        _write_manifest(directory, manifest)
        _refused(directory, f"no {key} entry")
    directory = _copy(tmp_path / "list")
    (directory / MANIFEST_NAME).write_text("[]\n", encoding="utf-8")
    _refused(directory, f"no {LEARN_MANIFEST_KEY} entry")


# --- Records (the manifest made to describe them, so only the record checks refuse) ------


def _heading(record: dict[str, Any], **changes: object) -> dict[str, Any]:
    return {**record, "source_heading": {**record["source_heading"], **changes}}


ALTERED: dict[str, tuple[Any, str]] = {
    "31D linked": (
        lambda r: [*r[:6], {**r[6], "article_numbers": ["31A", "31B", "31C", "31D"]}, r[7]],
        "omitted Articles are linked",
    ),
    "32A linked": (
        lambda r: [*r[:7], {**r[7], "article_numbers": ["32", "32A", "33", "34", "35"]}],
        "omitted Articles are linked",
    ),
    "31 printed and linked": (
        lambda r: [
            *r[:6],
            {
                **_heading(r[6], printed_articles=["31", "31A", "31B", "31C", "31D"]),
                "article_numbers": ["31", "31A", "31B", "31C"],
            },
            r[7],
        ],
        "omitted Articles are linked",
    ),
    "31D dropped from the printed list": (
        lambda r: [*r[:6], _heading(r[6], printed_articles=["31A", "31B", "31C"]), r[7]],
        "not as the source prints",
    ),
    "links reordered": (
        lambda r: [{**r[0], "article_numbers": ["13", "12"]}, *r[1:]],
        "article_numbers are not the printed, in force",
    ),
    "an extra link": (
        lambda r: [{**r[0], "article_numbers": ["12", "13", "14"]}, *r[1:]],
        "article_numbers are not the printed, in force",
    ),
    "a missing link": (
        lambda r: [{**r[0], "article_numbers": ["12"]}, *r[1:]],
        "article_numbers are not the printed, in force",
    ),
    "modules swapped": (lambda r: [r[1], r[0], *r[2:]], "not the expected eight"),
    "a module missing": (lambda r: r[:7], "not the expected eight"),
    "a module duplicated": (lambda r: [*r, r[7]], "not the expected eight"),
    "order_index True": (
        lambda r: [{**r[0], "order_index": True}, *r[1:]],
        "order_index is not a positive integer",
    ),
    "wrong but consistent page": (
        lambda r: [_heading(r[0], pdf_page=38, printed_page=7), *r[1:]],
        "not on the pages the source prints",
    ),
    "objective written": (
        lambda r: [{**r[0], "objective": "Invented text"}, *r[1:]],
        "objective and body are not null",
    ),
    "an extra field": (lambda r: [{**r[0], "extra": 1}, *r[1:]], "fields"),
    "a field of the wrong type": (
        lambda r: [{**r[0], "article_numbers": 5}, *r[1:]],
        "article_numbers is not a list",
    ),
}


@pytest.mark.parametrize("name", sorted(ALTERED))
def test_records_that_are_not_the_eight_adr_0013_modules_are_refused(
    tmp_path: Path, name: str
) -> None:
    directory = _copy(tmp_path)
    alter, match = ALTERED[name]
    _rewrite(directory, alter(_records(directory)))

    _refused(directory, match)


def test_a_stale_fingerprint_is_refused(tmp_path: Path) -> None:
    """A10: a changed record keeps its old review_sha256, so its review no longer applies."""
    directory = _copy(tmp_path)
    records = _records(directory)
    records[6] = {**records[6], "topic": "FUNDAMENTAL RIGHTS"}
    _rewrite(directory, records, refit=False)

    _refused(directory, "review_sha256 does not match")


def test_nothing_is_written_by_reading(tmp_path: Path) -> None:
    directory = _copy(tmp_path)
    before = {path.name: path.read_bytes() for path in directory.iterdir()}

    read_learn_artifact(directory)

    assert {path.name: path.read_bytes() for path in directory.iterdir()} == before
