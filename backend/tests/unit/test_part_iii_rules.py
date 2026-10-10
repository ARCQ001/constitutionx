"""Part III extraction rules on synthetic pages — REQ-ING-008, REQ-CNT-010; ADR 0012
(A3, H1–H7).

The approved PDF is never committed (REQ-GIT-015), so the rules are proven on
hand-built lines in the same span-level form the PDF reader produces. Every
text here is visibly synthetic (REQ-AGT-003).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from scripts.part_iii.model import SYMBOL_STAR, Line, Run, collapse
from scripts.part_iii.pages import (
    ExtractionError,
    Page,
    blocks,
    drop_chars,
    is_heading,
    note_label,
    split_page,
    starts_paragraph,
)
from scripts.part_iii.pdf import _style, merge_segments
from scripts.part_iii.render import RenderError, render, tight_joins
from scripts.part_iii.toc import toc_titles


def run(text: str, size: float = 9.0, **style: bool) -> Run:
    return Run(text, size, **style)


def line(page: int, x0: float, base: float, *runs: Run) -> Line:
    return Line(page, x0, base, runs)


def marker(label: str) -> Run:
    return Run(label, 6.0, symbol=label.startswith(SYMBOL_STAR))


# ------------------------------------------------------------------ model (H1, H3)


def test_a_superscript_digit_or_symbol_star_is_a_marker_not_text() -> None:
    assert marker("7").is_marker and marker("7").label == "7"
    assert marker(SYMBOL_STAR * 3).is_marker and marker(SYMBOL_STAR * 3).label == "***"
    assert not run("7").is_marker  # body-size digits are text
    assert not run("*").is_marker  # printed omission asterisks are text
    assert not Run("a", 6.0).is_marker


def test_markers_never_join_the_text_they_precede() -> None:
    printed = line(1, 60, 100, marker("7"), run("31D. Fixture heading", bold=True))

    assert printed.plain == "31D. Fixture heading"  # never "731D"
    assert printed.markers == ("7",)


def test_the_dominant_size_counts_visible_characters_only() -> None:
    note = line(1, 36, 50, run("Fixture note text here", 7.0), run(" —   ", 9.0))

    assert note.dominant_size == 7.0
    assert collapse("  a \n  b  ") == "a b"


# ------------------------------------------------------------- rendering (A3, H2)


def test_lines_join_with_a_space_or_tight_after_a_hyphen_or_em_dash() -> None:
    lines = [
        (1, [run("Fixture-  \n")]),
        (1, [run("word end.—  ")]),
        (1, [run("(1) next   part")]),
    ]

    assert render(lines) == "Fixture-word end.—(1) next part"
    assert tight_joins([runs for _, runs in lines]) == ["Fixture-word"]


def test_italics_are_marked_but_letterless_italics_are_plain() -> None:
    lines = [
        (
            1,
            [
                run("In sub-clause ("),
                run("g", italic=True),
                run(") of the "),
                run("x y", italic=True),
            ],
        ),
        (1, [run("z", italic=True), run(" end"), run(".—", italic=True), run(" more")]),
    ]

    assert render(lines) == "In sub-clause (_g_) of the _x y z_ end.— more"


def test_symbol_glyphs_are_never_italic_and_spaces_between_runs_collapse() -> None:
    assert render([(1, [run("a  ", italic=True), run("  b", symbol=True)])]) == "_a_ b"


def test_markers_become_the_callers_tokens() -> None:
    seen: list[tuple[int, str]] = []

    def token(page: int, label: str) -> str:
        seen.append((page, label))
        return f"[^{len(seen)}]"

    text = render([(3, [run("office "), marker("1"), run("[fixture words]")])], token)

    assert text == "office [^1][fixture words]"
    assert seen == [(3, "1")]


def test_a_marker_where_none_is_expected_or_an_underscore_is_refused() -> None:
    with pytest.raises(RenderError, match="marker"):
        render([(1, [marker("1"), run("note")])])
    with pytest.raises(RenderError, match="'_'"):
        render([(1, [run("fixture_word")])])


# ------------------------------------------------------------------ page structure


def test_headings_are_centred_lines_or_asterisks_alone() -> None:
    assert is_heading(line(1, 132.5, 300, run("Fixture Heading", italic=True)))
    assert is_heading(line(1, 64.3, 300, marker("2"), run("* * * *")))
    assert not is_heading(line(1, 72, 300, marker("2"), run("[(f)* * * *]")))
    assert not is_heading(line(1, 60, 300, run("12. Fixture.—Words")))


def test_a_page_splits_into_body_headings_and_notes() -> None:
    page = split_page(
        9,
        [
            line(9, 150, 420, run("Fixture Heading", italic=True)),
            line(9, 60, 400, run("12. Fixture.—Words "), marker("1"), run("[more]")),
            line(9, 36, 60, run("1.", 8.0), run(" ", 8.0), run("Fixture note one", 8.0)),
            line(9, 44, 50, run("continued.", 8.0)),
            line(9, 178, 15, run("6")),
        ],
    )

    assert [(heading, item.plain) for heading, item in page.items] == [
        (True, "Fixture Heading"),
        (False, "12. Fixture.—Words [more]"),
    ]
    assert list(page.notes) == ["1"]
    assert render([(9, runs) for runs in page.notes["1"].lines]) == "Fixture note one continued."


def test_body_text_below_the_notes_is_refused() -> None:
    with pytest.raises(ExtractionError, match="below the notes"):
        split_page(
            2,
            [line(2, 36, 60, run("1. Fixture note", 8.0)), line(2, 36, 40, run("Body text"))],
        )


@pytest.mark.parametrize(
    ("runs", "label", "rest", "no_stop"),
    [
        ((run("1.", 8.0), run(" ", 8.0), run("Fixture note", 8.0)), "1", "Fixture note", False),
        ((run("2  Fixture note", 8.0),), "2", "Fixture note", True),
        (
            (Run(SYMBOL_STAR * 2, 8.0, symbol=True), run(" Fixture note", 8.0)),
            "**",
            "Fixture note",
            False,
        ),
    ],
    ids=["numbered", "no-full-stop", "symbol-stars"],
)
def test_note_labels(runs: tuple[Run, ...], label: str, rest: str, no_stop: bool) -> None:
    found = note_label(Line(1, 36, 50, runs))

    assert found is not None
    assert (found[0], collapse("".join(r.text for r in found[1])), found[2]) == (
        label,
        rest,
        no_stop,
    )


def test_note_text_without_a_label_or_a_repeated_label_is_refused() -> None:
    with pytest.raises(ExtractionError, match="before any note label"):
        split_page(1, [line(1, 44, 50, run("orphan text", 8.0))])
    with pytest.raises(ExtractionError, match="printed twice"):
        split_page(1, [line(1, 36, 60, run("1. one", 8.0)), line(1, 36, 50, run("1. two", 8.0))])


def test_drop_chars_crosses_runs() -> None:
    assert [r.text for r in drop_chars([run("12"), run(". ab")], 3)] == [" ab"]


def test_paragraph_rules() -> None:
    first = line(1, 60, 400, run("(1) Fixture opening"))
    wrapped = line(1, 36, 390, run("continued words"))
    clause = line(1, 60, 380, run("(2) Next clause"))
    sub = line(1, 72, 366, run("(a) First item;"))
    sub2 = line(1, 72, 352, run("(b) Second item;"))
    tail = line(1, 36, 336, run("closing words of the clause"))
    near = line(1, 36, 330, run("(3) wraps like text"))

    assert starts_paragraph(None, first, 10.0)
    assert not starts_paragraph(first, wrapped, 10.0)  # less indented: a wrap
    assert starts_paragraph(wrapped, clause, 10.0)  # indented further
    assert starts_paragraph(clause, sub, 10.0)
    assert starts_paragraph(sub, sub2, 10.0)  # same indent, structural, wider gap
    assert starts_paragraph(sub2, tail, 10.0)  # not structural, but a clearly wider gap
    assert not starts_paragraph(tail, near, 10.0)  # structural-looking, ordinary spacing


def test_on_a_new_page_a_structural_opening_off_the_margin_starts_a_paragraph() -> None:
    previous = line(1, 60, 50, run("wrapped words"))

    assert starts_paragraph(previous, line(2, 60, 420, run("Explanation.—Fixture")), None)
    assert not starts_paragraph(previous, line(2, 36, 420, run("(1) wraps at the margin")), None)
    assert not starts_paragraph(previous, line(2, 60, 420, run("plain words")), None)


def test_blocks_close_at_headings_and_paragraph_starts() -> None:
    page = Page(1)
    page.items = [
        (False, line(1, 60, 400, run("12. Fixture.—Words"))),
        (False, line(1, 36, 390, run("more words"))),
        (True, line(1, 150, 375, run("Fixture Heading"))),
        (False, line(1, 60, 360, run("13. Fixture.—Words"))),
    ]

    found = blocks([page])

    assert [(block.heading, [item.plain for item in block.lines]) for block in found] == [
        (False, ["12. Fixture.—Words", "more words"]),
        (True, ["Fixture Heading"]),
        (False, ["13. Fixture.—Words"]),
    ]


# ---------------------------------------------------------------- the PDF layer


def test_segments_on_one_baseline_merge_left_to_right() -> None:
    merged = merge_segments(
        [
            line(1, 219.8, 205.1, run("the end")),
            line(1, 84, 205.0, run("(a) any")),
            line(1, 200.9, 205.2, run("for")),
            line(1, 60, 195.0, run("next line")),
        ]
    )

    assert [(item.x0, item.plain) for item in merged] == [
        (84, "(a) any for the end"),
        (60, "next line"),
    ]


def test_font_names_give_the_style() -> None:
    def char(name: str, size: float) -> Any:
        return SimpleNamespace(fontname=name, size=size)

    assert _style(cast(Any, char("ABCDEF+TimesNewRomanPS-BoldMT", 9.04))) == (
        9.0,
        True,
        False,
        False,
    )
    assert _style(cast(Any, char("TimesNewRomanPS-ItalicMT", 7.6))) == (7.6, False, True, False)
    assert _style(cast(Any, char("SymbolMT", 6.0))) == (6.0, False, False, True)


# --------------------------------------------------------------------- contents


def test_contents_titles_come_from_the_title_column_brackets_removed() -> None:
    lines = [
        line(5, 171, 400, run("Fixture Heading", italic=True)),
        line(5, 48, 380, run("12."), run(" "), run("Fixture title")),
        line(5, 86.4, 370, run("continued.")),
        line(
            6,
            48,
            360,
            run("[13."),
            run(" "),
            run("Gone item —"),
            run("Omitted", italic=True),
            run(".]"),
        ),
        line(6, 142, 350, run("Another Heading", italic=True)),
    ]

    assert toc_titles(lines, ["12", "13"]) == {
        "12": "Fixture title continued.",
        "13": "Gone item —Omitted.",
    }
    with pytest.raises(ExtractionError, match="no entry for Article 14"):
        toc_titles(lines, ["14"])
