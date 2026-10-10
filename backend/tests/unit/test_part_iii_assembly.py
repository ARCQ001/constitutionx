"""Part III assembly, output and command line on synthetic pages — REQ-ING-005,
REQ-ING-008, REQ-CNT-010; ADR 0012 (A2, A3, A4).

Two synthetic pages stand in for the PDF: an in-force Article with a marker,
a heading with its own note, and an omitted Article. Every text is visibly
synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import scripts.extract_part_iii as cli
from scripts.part_iii.grammar import record_problems
from scripts.part_iii.model import Line, Run
from scripts.part_iii.pages import ExtractionError
from scripts.part_iii.pdf import EXPECTED_SHA256, SourceMismatchError, verify_source
from scripts.part_iii.pipeline import (
    MANIFEST_KEY,
    Extraction,
    assemble,
    manifest_bytes,
    serialise,
)

EXPECTED = ("12", "12A")
OMITTED = frozenset({"12A"})
TITLES = {"12": "Fixture heading", "12A": "Gone fixture —Omitted."}


def _r(text: str, size: float = 9.0, **style: bool) -> Run:
    return Run(text, size, **style)


def _pages() -> dict[int, list[Line]]:
    return {
        40: [
            Line(
                40,
                60,
                400,
                (_r("12.", bold=True), _r(" Fixture heading.", bold=True), _r("—(1) Fixture")),
            ),
            Line(40, 36, 390, (_r("words with a "), Run("1", 6.0), _r("[bracket]."))),
            Line(40, 60, 376, (_r("(2) Second clause "), Run("1", 6.0), _r("[again]."))),
            Line(
                40,
                36,
                60,
                (
                    _r("1.", 8.0),
                    _r(" Fixture note, ", 8.0),
                    _r("ibid", 8.0, italic=True),
                    _r(".", 8.0),
                ),
            ),
        ],
        41: [
            Line(41, 132, 420, (Run("1", 6.0), _r("[Fixture Section]", italic=True))),
            Line(
                41,
                62,
                400,
                (
                    Run("2", 6.0),
                    _r("12A", bold=True),
                    _r(". ["),
                    _r("Gone.", italic=True),
                    _r("].—Omitted by"),
                ),
            ),
            Line(41, 36, 390, (_r("fixture,"), _r("1999", italic=True), _r("."))),
            Line(41, 36, 60, (_r("1.", 8.0), _r(" Heading note.", 8.0))),
            Line(41, 36, 50, (_r("2.", 8.0), _r(" Gone note.", 8.0))),
        ],
    }


def _assemble() -> Extraction:
    return assemble(_pages(), TITLES, EXPECTED, OMITTED)


def test_articles_are_assembled_with_renumbered_notes_and_titles() -> None:
    extraction = _assemble()
    first, omitted = extraction.records

    assert first["number"] == "12" and first["title"] == "Fixture heading"
    assert first["official_text"] == (
        "12. Fixture heading.—(1) Fixture words with a [^1][bracket].\n"
        "(2) Second clause [^1][again].\n"
        "---\n"
        "[^1]: Fixture note, _ibid_."
    )
    assert first["source_pages"] == {"pdf": [40, 40], "printed": [9, 9]}
    assert (omitted["number"], omitted["omitted"], omitted["title"]) == ("12A", True, TITLES["12A"])
    assert str(omitted["official_text"]).startswith(
        "[^1]12A. [_Gone._].—Omitted by fixture,_1999_."
    )
    assert all(record_problems(item) == [] for item in extraction.records)


def test_heading_notes_go_to_the_manifest_and_anomalies_are_listed() -> None:
    extraction = _assemble()

    assert extraction.subheading_notes == [
        {
            "heading": "[Fixture Section]",
            "pdf_page": 41,
            "printed_page": 10,
            "note": "Heading note.",
        }
    ]
    kinds = {(item["kind"], item.get("article")) for item in extraction.anomalies}
    assert ("note_cites_ibid", "12") in kinds
    assert ("no_space_before_digit", "12A") in kinds


def test_every_note_must_be_used_and_every_marker_resolved() -> None:
    pages = _pages()
    pages[41].append(Line(41, 36, 40, (Run("3.", 8.0), Run(" Unused note.", 8.0))))
    with pytest.raises(ExtractionError, match="no marker points to"):
        assemble(pages, TITLES, EXPECTED, OMITTED)

    pages = _pages()
    del pages[40][3]  # the note the markers on page 40 point to
    with pytest.raises(ExtractionError, match="no note 1 on PDF page 40"):
        assemble(pages, TITLES, EXPECTED, OMITTED)


def test_wrong_numbers_or_omissions_are_refused() -> None:
    with pytest.raises(ExtractionError, match="not the expected"):
        assemble(_pages(), TITLES, ("12",), OMITTED)
    with pytest.raises(ExtractionError, match="omitted in body"):
        assemble(_pages(), TITLES, EXPECTED, frozenset({"12"}))


def test_output_is_byte_identical_across_runs_and_described_by_the_manifest() -> None:
    first_jsonl, first_entry = serialise(EXPECTED_SHA256, _assemble())
    second_jsonl, second_entry = serialise(EXPECTED_SHA256, _assemble())

    assert first_jsonl == second_jsonl
    assert manifest_bytes({}, first_entry) == manifest_bytes({}, second_entry)
    output = first_entry["output"]
    assert isinstance(output, dict)
    assert output["records"] == 2 and output["omitted"] == ["12A"]
    assert "verified" not in first_jsonl.decode("utf-8")


def test_the_manifest_keeps_other_entries() -> None:
    merged = json.loads(manifest_bytes({"other": {"kept": True}}, {"x": 1}))

    assert merged == {"other": {"kept": True}, MANIFEST_KEY: {"x": 1}}


def test_any_file_but_the_approved_pdf_is_refused(tmp_path: Path) -> None:
    impostor = tmp_path / "not-the-source.pdf"
    impostor.write_bytes(b"%PDF-1.7 synthetic")

    with pytest.raises(SourceMismatchError):
        verify_source(impostor)
    assert cli.main(["--pdf", str(impostor), "--out-dir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()  # nothing written


def test_the_command_writes_then_verifies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "extract", lambda _pdf: (EXPECTED_SHA256, _assemble()))
    args = ["--pdf", "unused.pdf", "--out-dir", str(tmp_path)]

    assert cli.main(args) == 0
    assert cli.main([*args, "--verify"]) == 0
    (tmp_path / "part_iii_articles.jsonl").write_bytes(b"tampered\n")
    assert cli.main([*args, "--verify"]) == 1


def test_an_extraction_failure_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(_pdf: Path) -> tuple[str, Extraction]:
        raise ExtractionError("synthetic failure")

    monkeypatch.setattr(cli, "extract", failing)

    assert cli.main(["--pdf", "unused.pdf", "--out-dir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()
