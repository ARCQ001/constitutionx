"""The whole-Constitution extractor's rules on synthetic lines — Learn (2026-10), ADR 0019.

Each case reproduces a printed form found in the approved PDF (named in the test) with visibly
synthetic words: notes below a printed rule, a page with no rule, a page of notes only that
continues an earlier note, a running head, asterisk markers, a Symbol-font asterisk at body
size, an omitted sub-heading, a marker whose note is not printed, and stacked oath forms.
"""

from __future__ import annotations

from scripts.constitution.corrections import ORPHAN_NOTE
from scripts.constitution.extract import (
    _join_continuations,
    _omitted_heading,
    _star_markers,
    _starts_paragraph,
    _symbol_asterisks,
    indent_level,
    note_label,
    paragraphs,
    render_unit,
    split_page,
    visual_check_reasons,
)
from scripts.part_iii.model import SYMBOL_STAR, Line, Run


def _line(page: int, x0: float, base: float, *runs: Run) -> Line:
    return Line(page, x0, base, tuple(runs))


def _r(text: str, size: float = 9.0, **style: bool) -> Run:
    return Run(text, size, **style)


def test_notes_are_the_lines_below_the_rule() -> None:
    lines = [
        _line(5, 60, 400, _r("1. Fixture body line "), _r("1", 6.0), _r("[text].")),
        _line(5, 48, 150, _r("1. Fixture note at an indented margin", 8.0)),  # PDF 311: x0 48
        _line(5, 58, 140, _r("continued fixture note.", 8.0)),
    ]
    page = split_page(5, lines, rule=160.0)
    assert list(page.body) == [0]
    assert list(page.notes) == ["1"]
    assert len(page.notes["1"].lines) == 2


def test_without_a_rule_a_body_size_table_is_not_taken_for_notes() -> None:
    lines = [
        _line(6, 36, 300, _r("1. Fixture row 75 Fixture 58.23", 8.0)),
        _line(6, 36, 290, _r("2. Fixture row printed at body size")),  # PDF 390: rows at 9 pt
    ]
    page = split_page(6, lines, rule=None)
    assert page.notes == {} and len(page.body) == 2


def test_a_page_of_notes_only_continues_an_earlier_note() -> None:
    first = split_page(7, [
        _line(7, 60, 300, _r("Fixture body.")),
        _line(7, 36, 100, _r("1. Fixture long note,", 7.0)),
    ], rule=120.0)  # fmt: skip
    second = split_page(8, [
        _line(8, 48, 450, _r("(Foot-note Continue),—", 7.0)),  # PDF 316
        _line(8, 70, 440, _r("the fixture note goes on.", 7.0)),
    ])  # fmt: skip
    pages = {7: first, 8: second}
    _join_continuations(pages, [7, 8])
    assert second.body == {}
    assert len(pages[7].notes["1"].lines) == 3


def test_the_running_head_and_folio_are_not_text() -> None:
    lines = [
        _line(9, 36, 458, _r("3 THE CONSTITUTION OF INDIA")),  # PDF 34
        _line(9, 120, 446, _r("(Part I.—Fixture title)")),
        _line(9, 60, 430, _r("Fixture body.")),
        _line(9, 178, 16, _r("2")),
    ]
    page = split_page(9, lines)
    assert [line.plain for line in page.body.values()] == ["Fixture body."]


def test_star_labels_and_markers() -> None:
    label = note_label(_line(1, 36, 50, _r(SYMBOL_STAR, 5.0, symbol=True), _r("*", 5.0),
                             _r(" Fixture note.", 8.0)))  # fmt: skip
    assert label is not None and label[0] == "**"  # PDF 395: a Symbol and a plain asterisk
    numeric = note_label(_line(1, 36, 50, _r("1.Fixture note without a space.", 8.0)))
    assert numeric is not None and numeric[0] == "1"  # PDF 229: "1.Art 338B"
    notes = {"*": object()}
    attached = _star_markers(_line(1, 36, 300, _r("the Union territory of *Fixtureville")), notes)  # type: ignore[arg-type]
    assert [r.is_marker for r in attached.runs] == [False, True, False]  # PDF 57
    spaced = _star_markers(_line(1, 72, 300, _r("* * * *")), notes)  # type: ignore[arg-type]
    assert not any(r.is_marker for r in spaced.runs)


def test_a_body_size_symbol_asterisk_is_a_marker_only_when_noted() -> None:
    row = _line(1, 72, 300, _r(SYMBOL_STAR, 9.0, symbol=True), _r("* * *"))
    assert _symbol_asterisks(row, {"*": object()}).runs[0].is_marker  # type: ignore[dict-item]
    decoded = _symbol_asterisks(row, {})
    assert decoded.plain == "** * *" and not decoded.runs[0].is_marker


def test_an_omitted_sub_heading_is_known_by_its_note() -> None:
    page = split_page(2, [
        _line(2, 64, 300, _r("2", 6.0), _r("* * * *")),
        _line(2, 36, 50, _r("2. Sub-heading \"Fixture\" omitted by s. 5.", 8.0)),
    ], rule=60.0)  # fmt: skip
    assert _omitted_heading(page.body[0], page.notes)
    other = split_page(3, [
        _line(3, 64, 300, _r("2", 6.0), _r("* * * *")),
        _line(3, 36, 50, _r("2. Cls. (2) and (3) omitted by s. 29.", 8.0)),
    ], rule=60.0)  # fmt: skip
    assert not _omitted_heading(other.body[0], other.notes)


def test_a_marker_without_a_printed_note_gets_the_editorial_note() -> None:
    page = split_page(4, [_line(4, 60, 300, _r("1. Fixture by the Governor "), _r("1", 6.0),
                                _r("*** of a State."))])  # fmt: skip
    orphans: set[tuple[int, str]] = set()
    text = render_unit([[page.body[0]]], {4: page}, set(), orphans, by_line=False)
    assert orphans == {(4, "1")}
    assert text.endswith(ORPHAN_NOTE.format(page=4))


def test_visual_check_reasons() -> None:
    oath = '"I, A.B., do swear in the name of God that I will\nsolemnly affirm\nfaithfully."'
    assert any("stacked" in r for r in visual_check_reasons(oath, False))
    salary = "The Chief Justice .. 10,000 rupees."
    assert any("leader dots" in r for r in visual_check_reasons(salary, False))
    assert visual_check_reasons("1. Fixture.", False) == []
    assert visual_check_reasons("1. Fixture.", True) != []


def test_indent_levels() -> None:
    assert [indent_level(x) for x in (36, 60, 74, 84, 96, 112)] == [0, 0, 1, 2, 3, 4]


def test_a_wrapped_clause_reference_at_the_margin_continues_the_paragraph() -> None:
    previous = _line(9, 60, 400, _r("(3) Fixture text as is mentioned in clause"))
    wrapped = _line(9, 36, 389, _r("(1) is in operation, fixture text."))  # PDF 249: art. 360(3)
    assert not _starts_paragraph(previous, wrapped, 10.0)
    clause = _line(9, 60, 389, _r("(2) Fixture next clause."))
    assert _starts_paragraph(_line(9, 60, 400, _r("Fixture end of clause.")), clause, 10.0)


def _grouped(lines: list[Line], min_gap: float) -> list[list[str]]:
    pages = {10: split_page(10, [])}
    pages[10].min_gap = min_gap
    return [[line.plain for line in p] for p in paragraphs(lines, pages)]


def test_a_loosely_spaced_list_item_stays_one_paragraph() -> None:
    lines = [  # PDF 81, article 110(1)(b): items at 11.5 pt on a page whose prose is at 9.8
        _line(10, 60, 400, _r("110. Fixture opening line, namely:—")),
        _line(10, 72, 388, _r("(b) the fixture item that wraps and is")),
        _line(10, 60, 376.5, _r("continued at a looser spacing over")),
        _line(10, 60, 365, _r("three lines;")),
        _line(10, 72, 352.7, _r("(c) the next fixture item;")),
    ]
    assert [len(p) for p in _grouped(lines, 9.84)] == [1, 3, 1]


def test_a_tail_back_at_the_margin_after_a_list_item_is_its_own_paragraph() -> None:
    lines = [  # PDF 92, article 131: "(c) between two or more States," then "if and in so far"
        _line(10, 72, 400, _r("(c) between two fixture parties,")),
        _line(10, 36, 388, _r("if and in so far as the fixture tail runs on")),
        _line(10, 36, 379, _r("to its end.")),
    ]
    assert [len(p) for p in _grouped(lines, 9.0)] == [1, 2]


def test_a_clause_after_a_list_item_opens_a_paragraph_on_a_loose_page() -> None:
    lines = [  # PDF 107, article 168: "(b) in other States, one House." then "(2) Where"
        _line(10, 84, 400, _r("(b) in other fixture places, one House.")),
        _line(10, 60, 388.8, _r("(2) Where there are two fixture Houses, one shall be")),
        _line(10, 36, 377.8, _r("known by a fixture name.")),
    ]
    assert [len(p) for p in _grouped(lines, 11.0)] == [1, 2]


def test_the_next_item_of_a_list_opens_its_own_paragraph() -> None:
    lines = [  # PDF 158, article 243Q: "(b) …; and" then "(c)" at the same indent
        _line(10, 72, 400, _r("(b) a fixture council for a smaller area; and")),
        _line(10, 72, 388.8, _r("(c) a fixture corporation for a larger area,")),
    ]
    assert [len(p) for p in _grouped(lines, 11.0)] == [1, 1]


def test_an_entry_wrapping_to_a_hanging_indent_stays_one_paragraph() -> None:
    lines = [  # PDF 380, Eleventh Schedule: "13. … other means of" then "communication." 30 pt in
        _line(10, 60, 400, _r("13. Fixture roads, bridges and other means of")),
        _line(10, 90, 390.4, _r("fixture communication.")),
        _line(10, 60, 381.3, _r("14. Fixture electrification.")),
    ]
    assert [len(p) for p in _grouped(lines, 9.1)] == [2, 1]


def test_a_run_in_heading_wrapping_before_its_first_clause_stays_one_paragraph() -> None:
    lines = [  # PDF 323, Sixth Schedule set 12 pt in: "8. … taxes.—" then "(1) The Regional"
        _line(10, 72, 400, _r("8. Fixture powers to assess and to impose taxes.—")),
        _line(10, 48, 390.4, _r("(1) The fixture council for an autonomous region in")),
        _line(10, 48, 380.9, _r("respect of all fixture lands.")),
    ]
    assert [len(p) for p in _grouped(lines, 9.5)] == [3]


def test_a_mid_sentence_line_continues_but_a_heading_does_not() -> None:
    prose = [  # PDF 113, article 182: a heading that wraps, then text at 11.4 pt (page min 9.1)
        _line(10, 60, 400, _r("182. The fixture heading of the")),
        _line(10, 36, 388.6, _r("Council.—The fixture text of every Council shall, as")),
        _line(10, 36, 377.1, _r("soon as may be, do the fixture thing.")),
    ]
    assert [len(p) for p in _grouped(prose, 9.12)] == [3]
    heading = [  # PDF 33: "PART I" then its title, both centred capitals
        _line(10, 190, 400, _r("PART I")),
        _line(10, 150, 380, _r("THE FIXTURE AND ITS TERRITORY")),
    ]
    assert [len(p) for p in _grouped(heading, 9.0)] == [1, 1]
