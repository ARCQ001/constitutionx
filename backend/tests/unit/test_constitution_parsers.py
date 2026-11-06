"""The contents parser and the body scanner on synthetic lines — Learn inventory (2026-10).

Each case reproduces a printed form found in the approved PDF (named in the test), with
visibly synthetic titles: hyphenated and spaced Article suffixes, a stop after a space,
omitted entries, a Part title printed after ``Omitted``, marker-led and asterisk-led body
headings, small-capital Chapter headings not centred, and an Appendix's own Schedules.
"""

from __future__ import annotations

from scripts.constitution.body import article_number, scan
from scripts.constitution.contents import Entry, parse_contents
from scripts.part_iii.model import Line, Run


def _line(x0: float, *runs: Run, base: float = 400.0) -> Line:
    return Line(10, x0, base, tuple(runs))


def _r(text: str, size: float = 9.0, bold: bool = False) -> Run:
    return Run(text, size, bold=bold)


def _contents(*lines: Line) -> list[Entry]:
    return parse_contents({10: list(lines)})


def test_contents_article_suffix_forms_name_the_body_identifier() -> None:
    entries = _contents(
        _line(160, _r("PART IX", bold=True)),
        _line(130, _r("THE FIXTURE PART")),
        _line(48, _r("243-I. Fixture finance title.")),  # PDF 18 prints ``243-I.``
        _line(48, _r("243-O. Fixture bar title.")),
        _line(48, _r("371B .    Fixture spaced stop.")),  # PDF 28: a space before the stop
    )
    articles = [e for e in entries if e.kind == "article"]
    assert [a.ident for a in articles] == ["243I", "243O", "371B"]
    assert articles[2].title == "Fixture spaced stop."
    assert all(a.part == "IX" for a in articles)


def test_contents_omitted_entries() -> None:
    entries = _contents(
        _line(160, _r("PART VI", bold=True)),
        _line(130, _r("THE FIXTURE STATES")),
        _line(47, _r("[238. "), _r(" ", 0.0), _r("Omitted.] ")),  # no title at all
        _line(48, _r("306. Fixture power of certain States to")),
        _line(86, _r("impose fixture restrictions.⎯Omitted")),  # no stop after Omitted
        # PDF 6: ``[31. Compulsory acquisition of property —Omitted.]`` (no stop before the dash)
        _line(
            48,
            _r("[31. "),
            _r(" ", 0.0),
            _r("Fixture acquisition "),
            _r("—", 10.0),
            _r("Omitted.]"),
        ),
    )
    articles = {e.ident: e for e in entries if e.kind == "article"}
    assert articles["238"].omitted and articles["238"].title == ""
    assert articles["306"].omitted
    assert (
        articles["306"].title == "Fixture power of certain States to impose fixture restrictions."
    )
    assert articles["31"].omitted and articles["31"].title == "Fixture acquisition."


def test_contents_part_printed_after_omitted_and_hyphen_join() -> None:
    entries = _contents(
        _line(140, _r("[PART VII.⎯Omitted]", bold=True)),
        _line(86, _r("THE FIXTURE STATES IN PART B")),
        _line(160, _r("PART V", bold=True)),
        _line(140, _r("CHAPTER V.⎯COMPTROLLER AND AUDITOR-")),
        _line(150, _r("GENERAL OF FIXTURE")),
    )
    part_vii = entries[0]
    assert part_vii.kind == "part" and part_vii.omitted
    assert part_vii.title == "THE FIXTURE STATES IN PART B"
    chapter = next(e for e in entries if e.kind == "chapter")
    assert chapter.title == "COMPTROLLER AND AUDITOR-GENERAL OF FIXTURE"


def test_contents_subheading_starts_left_of_100_but_right_of_continuations() -> None:
    entries = _contents(
        _line(160, _r("PART VI", bold=True)),
        _line(130, _r("THE FIXTURE STATES")),
        _line(48, _r("193. Fixture penalty for sitting before making oath")),
        _line(86, _r("under fixture article.")),  # a continuation (x0 ≤ 87)
        _line(96, _r("Powers, privileges and fixtures of State Legislatures and")),  # PDF 15
        _line(178, _r("their Members")),
        _line(48, _r("194. Fixture powers.")),
    )
    kinds = [(e.kind, e.title) for e in entries if e.kind in ("article", "subheading")]
    assert kinds == [
        ("article", "Fixture penalty for sitting before making oath under fixture article."),
        ("subheading", "Powers, privileges and fixtures of State Legislatures and their Members"),
        ("article", "Fixture powers."),
    ]


def test_contents_schedule_parts_and_omitted_part() -> None:
    entries = _contents(
        _line(160, _r("SCHEDULES", bold=True)),
        _line(36, _r("SECOND SCHEDULE", bold=True)),
        _line(60, _r("PART A—Fixture provisions as to the President.")),
        _line(60, _r("PART B—[Omitted.]")),
        _line(36, _r("APPENDIX II.—Fixture Order, 2019.", bold=True)),
    )
    parts = [e for e in entries if e.kind == "schedule_part"]
    assert [p.ident for p in parts] == ["Second Schedule, PART A", "Second Schedule, PART B"]
    assert not parts[0].omitted and parts[1].omitted and parts[1].title == ""
    assert entries[-1].kind == "appendix" and entries[-1].ident == "Appendix II"


def test_article_number_skips_markers_brackets_and_asterisks() -> None:
    # PDF 143: ``3*[239A.`` — a superscript, an asterisk note mark and a bracket
    assert (
        article_number(_line(60, _r("3", 6.0), _r("*["), _r("239A.  Fixture.", bold=True)))
        == "239A"
    )
    # PDF 168 and 276: ``243  ZI.`` and ``[371-I.``
    assert article_number(_line(60, _r("243  ZI. Fixture.", bold=True))) == "243ZI"
    assert (
        article_number(_line(60, _r("1", 6.0), _r("["), _r("371-I.  Fixture", bold=True))) == "371I"
    )
    # 21 and 21A stay distinct
    assert article_number(_line(60, _r("21. Fixture.", bold=True))) == "21"
    assert article_number(_line(60, _r("21A. Fixture.", bold=True))) == "21A"
    # a numbered paragraph that is not bold is never an Article heading
    assert article_number(_line(60, _r("3. Fixture paragraph."))) is None


def test_scan_chapter_not_centred_and_appendix_schedules_ignored() -> None:
    pages = {
        32: [_line(160, _r("PREAMBLE", bold=True))],
        87: [
            _line(160, _r("PART V", bold=True)),
            # PDF 87: a small-capital Chapter heading starting at x0 80
            _line(80, _r("C"), _r("HAPTER ", 7.0), _r("III.—L"), _r("EGISLATIVE FIXTURE", 7.0)),
            _line(60, _r("123. Fixture power.", bold=True)),
        ],
        382: [
            _line(154, _r("APPENDIX I", bold=True)),
            _line(133, _r("THE FIRST SCHEDULE", 10.0)),  # the amending Act's own Schedule
        ],
    }
    kinds = [(s.kind, s.ident) for s in scan(pages)]
    assert kinds == [
        ("preamble", "Preamble"),
        ("part", "Part V"),
        ("chapter", "III"),
        ("article", "123"),
        ("appendix", "Appendix I"),
    ]
