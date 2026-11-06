"""The structured reading layouts and the Article 320 source gap — Learn (2026-10), ADR 0019.

Checks the committed records: the eleven layout units carry a structure whose words are exactly
their official text's words, the relationships the page shows are kept (an oath's stacked
choice, a table's rows and columns, a list's entries), and every other record has none.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.schemas.jsonb.constitution import SourceGap, Structure
from scripts.constitution.layout import PositionedChar
from scripts.constitution.structure import (
    STRUCTURED,
    Token,
    _entry_edge,
    gap_edge,
    structure_words,
    words,
)

TEXT = Path(__file__).resolve().parents[2] / "data" / "processed" / "constitution_text.jsonl"


def _records() -> dict[str, dict[str, Any]]:
    lines = TEXT.read_text(encoding="utf-8").splitlines()
    return {r["key"]: r for r in map(json.loads, lines)}


def _tables(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [b for b in record["structure"]["blocks"] if b["type"] == "table"]


def test_only_the_eleven_units_are_structured_and_their_words_are_the_text() -> None:
    for key, record in _records().items():
        if key in STRUCTURED:
            assert record["layout"] == "structured", key
            Structure.model_validate(record["structure"])
            body = record["official_text"].split("\n---\n")[0]
            assert structure_words(record["structure"]) == words(body), key
        else:
            assert record["structure"] is None and record["layout"] != "structured", key


def test_each_stacked_oath_is_one_sentence_with_a_choice() -> None:
    records = _records()
    for key, expected in (("article:60", 1), ("article:69", 1), ("article:159", 1),
                          ("schedule:third", 9)):  # fmt: skip
        body = records[key]["official_text"].split("\n---\n")[0]
        assert body.split("\n").count("solemnly affirm") == expected, key
        paragraphs = [b for b in records[key]["structure"]["blocks"] if b["type"] == "paragraph"]
        choices = [s["choices"] for b in paragraphs for s in b["segments"] if "choices" in s]
        assert choices == [["swear in the name of God", "solemnly affirm"]] * expected, key


def test_the_first_schedule_keeps_names_and_territories_apart() -> None:
    records = _records()
    states = _tables(records["schedule_part:first/I"])[0]
    names = [r["cells"][0] for r in states["rows"] if r["kind"] == "row"]
    assert len(names) == 28 and "6. Madhya Pradesh" in names
    assert all(r["cells"][1].lstrip("[^0123456789]").startswith("The territor")
               for r in states["rows"] if r["kind"] == "row")  # fmt: skip
    territories = _tables(records["schedule_part:first/II"])[0]
    andaman = next(r for r in territories["rows"] if "Andaman" in r["cells"][0])
    assert andaman["cells"][0] == "[^2][2.] The Andaman and Nicobar Islands"
    assert any(r["repeated_header"] == "Name Territories" for r in territories["rows"])


def test_the_fourth_schedule_puts_each_seat_count_with_its_state() -> None:
    table = _tables(_records()["schedule:fourth"])[0]
    first = table["rows"][0]["cells"]
    assert first == ["1.", "Andhra Pradesh", "[^2][11]"]  # leader dots are layout, not words
    rows = [r for r in table["rows"] if r["kind"] == "row"]
    assert len(rows) == 31 and all(len(r["cells"]) == 3 for r in rows)
    assert rows[-1]["cells"][1:] == ["Jammu and Kashmir", "4]"]
    assert table["rows"][-1]["kind"] == "total" and table["rows"][-1]["cells"][2] == "[^36][233]"


def test_the_second_schedule_rows_and_the_recorded_relocation() -> None:
    record = _records()["schedule_part:second/PART_D"]
    rows = [r["cells"] for t in _tables(record) for r in t["rows"]]
    assert rows[:2] == [["The Chief Justice", "[^2][10,000 rupees.].[^3]"],
                        ["Any other Judge", "[^4][9,000 rupees.].[^5]"]]  # fmt: skip
    assert (
        len(record["structure"]["corrections"]) == 1
        and "PDF 296" in record["structure"]["corrections"][0]
    )


def test_the_enclave_tables_have_every_printed_entry() -> None:
    record = _records()["appendix:I"]
    indian, _, bangladeshi, _ = _tables(record)
    for table, count, total in ((indian, 111, "17160.63"), (bangladeshi, 51, "7,110.02")):
        labels = [r["cells"][0] for r in table["rows"] if r["kind"] == "row" and r["cells"][0]]
        assert [int(re.sub(r"\D", "", label)) for label in labels] == list(range(1, count + 1))
        assert table["rows"][-1]["kind"] == "total" and table["rows"][-1]["cells"][-1] == total
        assert len(table["columns"]) == 6 and table["columns"][0] == "Sl. No."


def test_the_eighth_schedule_lists_twenty_two_languages() -> None:
    blocks = _records()["schedule:eighth"]["structure"]["blocks"]
    entries = [b for b in blocks if b["type"] == "paragraph"]
    assert len(entries) == 22 and entries[-1]["segments"][0]["text"] == "[^11][22.] Urdu."


def test_article_320_keeps_its_printed_text_and_records_the_gap() -> None:
    record = _records()["article:320"]
    assert record["extraction_status"] == "source_defect"
    assert "or the State Public Service\n(a) on all matters" in record["official_text"]
    (gap,) = [SourceGap.model_validate(g) for g in record["source_gaps"]]
    assert gap.status == "kept_as_printed"  # owner decision D2, 28 Oct 2026
    assert {w.pdf_page for w in gap.witnesses} == {384, 420}
    assert all(
        w.text == "Commission, as the case may be, shall be consulted—" for w in gap.witnesses
    )
    assert "Commission, as the case may be" not in record["official_text"]


def _char(text: str, x0: float, width: float = 4.0) -> PositionedChar:
    return PositionedChar(text, x0, x0 + width, 9.0)


def test_a_first_schedule_entry_splits_where_it_begins_or_at_a_column_gap() -> None:
    tokens = [Token("[^19][Odisha]", 66), Token("The", 94), Token("territories", 110)]
    assert _entry_edge([Token("[^18][10.]", 41), *tokens]) == 94  # PDF 287: a 3.2 pt gap only
    assert _entry_edge([Token("and", 62), Token("Nicobar", 75)]) is None  # not a row's first line
    chars = [_char("a", 62), _char("n", 66), _char("d", 70), _char("s", 121)]
    assert gap_edge(chars, 95, 130) == 121  # PDF 292 "and Diu | section 4": a 47 pt gap
    assert gap_edge([_char("P", 54), _char("r", 58)], 95, 130) == float("inf")  # name only
