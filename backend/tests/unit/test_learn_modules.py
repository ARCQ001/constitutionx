"""Learn module extraction on synthetic pages — REQ-ING-008; ADR 0013 (A1–A4, A7–A10, P3, P4).

One synthetic page stands in for the PDF: the Part title lines, a titled
sub-heading with two Articles, the omitted sub-heading with one, and a
bracketed sub-heading whose second Article is omitted. Every text is visibly
synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import scripts.extract_part_iii as cli
from scripts.part_iii.articles import EXPECTED_OMITTED
from scripts.part_iii.model import Line, Run
from scripts.part_iii.modules import (
    EXPECTED_HEADINGS,
    FINGERPRINT_FIELD,
    MODULE_FIELDS,
    OMITTED_HEADING,
    SOURCE_CHECKSUM,
    TOPIC,
    HeadingGroup,
    fingerprint,
    module_problems,
    module_records,
)
from scripts.part_iii.pages import ExtractionError
from scripts.part_iii.pdf import EXPECTED_SHA256
from scripts.part_iii.pipeline import (
    LEARN_MANIFEST_KEY,
    LEARN_OUTPUT_NAME,
    MANIFEST_KEY,
    Extraction,
    learn_modules,
    serialise,
    serialise_modules,
)

PART_TITLE = ("PART X", "FIXTURE RIGHTS")
HEADINGS = (
    ("Fixture group", ("12", "13")),
    (OMITTED_HEADING, ("14",)),
    ("[Fixture bracket]", ("14A", "14B")),
)
OMITTED = frozenset({"14", "14B"})
NUMBERS = ("12", "13", "14", "14A", "14B")


def _heading(base: float, text: str) -> Line:
    return Line(40, 130, base, (Run(text, 9.0),))


def _article(base: float, number: str) -> list[Line]:
    return [
        Line(40, 60, base, (Run(f"{number}.", 9.0, bold=True), Run(" Fixture words", 9.0))),
        Line(40, 36, base - 10, (Run("continued fixture text.", 9.0),)),
    ]


def _page() -> dict[int, list[Line]]:
    return {
        40: [
            _heading(700, "PART X"),
            _heading(690, "FIXTURE RIGHTS"),
            _heading(680, "Fixture group"),
            *_article(660, "12"),
            *_article(636, "13"),
            _heading(612, "* * * *"),
            *_article(592, "14"),
            _heading(568, "[Fixture bracket]"),
            *_article(548, "14A"),
            *_article(524, "14B"),
        ]
    }


def _records(numbers: tuple[str, ...] = NUMBERS) -> list[dict[str, object]]:
    return [{"number": number, "omitted": number in OMITTED} for number in numbers]


def _extract(
    page: dict[int, list[Line]] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    return learn_modules(page or _page(), _records(), EXPECTED_SHA256, HEADINGS, PART_TITLE)


def test_modules_are_the_titled_headings_in_printed_order() -> None:
    modules, unmapped = _extract()

    assert [(item["order_index"], item["title"]) for item in modules] == [
        (1, "Fixture group"),
        (2, "[Fixture bracket]"),
    ]
    assert all(set(item) == MODULE_FIELDS for item in modules)
    assert modules[1]["source_heading"] == {
        "text": "[Fixture bracket]",
        "pdf_page": 40,
        "printed_page": 9,
        "printed_articles": ["14A", "14B"],
    }
    assert all(item["topic"] == TOPIC for item in modules)
    assert all(item["source_checksum"] == SOURCE_CHECKSUM for item in modules)
    assert unmapped == [
        {
            "heading": OMITTED_HEADING,
            "pdf_page": 40,
            "printed_page": 9,
            "articles": ["14"],
            "reason": "omitted sub-heading, no title: no module (ADR 0013, A1)",
        }
    ]


def test_omitted_articles_and_the_omitted_heading_are_never_linked() -> None:
    modules, _ = _extract()

    mappings = [item["article_numbers"] for item in modules]
    assert mappings == [["12", "13"], ["14A"]]
    linked = {number for numbers in mappings if isinstance(numbers, list) for number in numbers}
    assert linked == {"12", "13", "14A"} and not linked & OMITTED
    assert all(item["title"] != OMITTED_HEADING for item in modules)


def test_objective_and_body_are_null_and_nothing_is_verified() -> None:
    modules, _ = _extract()

    assert all(item["objective"] is None and item["body"] is None for item in modules)
    assert all(module_problems(item, OMITTED) == [] for item in modules)
    assert "verif" not in json.dumps(modules)


def _set(record: dict[str, object], path: str, value: object) -> dict[str, object]:
    """A copy of ``record`` with ``path`` (``key`` or ``source_heading.key``) set to ``value``."""
    key, _, inner = path.partition(".")
    if not inner:
        return {**record, key: value}
    heading = record[key]
    assert isinstance(heading, dict)
    return {**record, key: {**heading, inner: value}}


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("title", "Fixture group renamed"),
        ("topic", "Another topic"),
        ("order_index", 2),
        ("objective", "Invented text"),
        ("body", "Invented text"),
        ("source_checksum", "sha256:" + "0" * 64),
        ("source_heading.text", "Fixture group renamed"),
        ("source_heading.pdf_page", 41),
        ("source_heading.printed_page", 10),
        ("source_heading.printed_articles", ["13", "12"]),
        ("source_heading.printed_articles", ["12", "13", "13A"]),
        ("article_numbers", ["13", "12"]),
        ("article_numbers", ["12"]),
        ("article_numbers", ["12", "13", "13A"]),
    ],
)
def test_any_change_to_a_record_or_its_mapping_voids_its_fingerprint(
    path: str, value: object
) -> None:
    """A10: every field, the source metadata and the ordered links are bound to the fingerprint."""
    module = _extract()[0][0]
    altered = _set(module, path, value)

    assert fingerprint(altered) != module[FINGERPRINT_FIELD]
    assert "review_sha256 does not match" in module_problems(altered, OMITTED)


def _refit(record: dict[str, object]) -> dict[str, object]:
    return {**record, FINGERPRINT_FIELD: fingerprint(record)}


PAGE_RANGE = "source_heading.pdf_page is not an integer from 37 to 51"
PAGE_OFFSET = "source_heading.printed_page is not the integer pdf_page - 31"
PRINTED = "source_heading.printed_articles is not a list of distinct Article numbers"
LINKS = "article_numbers is not a list of distinct Article numbers"


@pytest.mark.parametrize(
    ("path", "value", "problem"),
    [
        ("order_index", True, "order_index is not a positive integer"),
        ("order_index", 2.0, "order_index is not a positive integer"),
        ("order_index", "2", "order_index is not a positive integer"),
        ("order_index", 0, "order_index is not a positive integer"),
        ("source_heading.pdf_page", True, PAGE_RANGE),
        ("source_heading.pdf_page", 40.0, PAGE_RANGE),
        ("source_heading.pdf_page", "40", PAGE_RANGE),
        ("source_heading.pdf_page", None, PAGE_RANGE),
        ("source_heading.pdf_page", 36, PAGE_RANGE),
        ("source_heading.pdf_page", 52, PAGE_RANGE),
        ("source_heading.printed_page", True, PAGE_OFFSET),
        ("source_heading.printed_page", 9.0, PAGE_OFFSET),
        ("source_heading.printed_page", "9", PAGE_OFFSET),
        ("source_heading.printed_page", 10, PAGE_OFFSET),
        ("source_heading.printed_articles", [14, 15], PRINTED),
        ("source_heading.printed_articles", "14A14B", PRINTED),
        ("source_heading.printed_articles", [], PRINTED),
        ("source_heading.printed_articles", ["14A", "14A"], PRINTED),
        ("source_heading.printed_articles", ["14a", "14B"], PRINTED),
        ("source_heading.printed_articles", None, PRINTED),
        ("source_heading.text", True, "source_heading.text is not unpadded, non-empty text"),
        ("source_heading.text", " [Fixture bracket]", "source_heading.text is not unpadded"),
        ("article_numbers", [14], LINKS),
        ("article_numbers", "14A", LINKS),
        ("article_numbers", ["14A", "14A"], LINKS),
        ("article_numbers", None, LINKS),
        ("article_numbers", ["14A", "14B"], "article_numbers are not the printed, in force"),
        ("article_numbers", [], "article_numbers are not the printed, in force"),
        ("title", True, "title is not non-empty text"),
        ("title", "", "title is not non-empty text"),
        ("title", OMITTED_HEADING, "the omitted sub-heading is no module"),
        ("topic", True, "topic is not 'Fundamental Rights'"),
        ("source_checksum", None, "source_checksum is not the approved PDF"),
    ],
)
def test_a_malformed_field_is_reported_never_raised(path: str, value: object, problem: str) -> None:
    """Types are checked before any comparison or arithmetic: a bool or float is no integer."""
    module = _extract()[0][1]

    problems = module_problems(_refit(_set(module, path, value)), OMITTED)

    assert any(found.startswith(problem) for found in problems), problems


@pytest.mark.parametrize(("pdf_page", "printed_page"), [(0, -31), (36, 5), (52, 21), (531, 500)])
def test_an_impossible_but_consistent_page_pair_is_refused(
    pdf_page: int, printed_page: int
) -> None:
    module = _extract()[0][1]
    heading = _set(module, "source_heading.pdf_page", pdf_page)
    altered = _set(heading, "source_heading.printed_page", printed_page)

    assert PAGE_RANGE in module_problems(_refit(altered), OMITTED)


def test_a_malformed_shape_is_reported_never_raised() -> None:
    module = _extract()[0][1]
    heading = module["source_heading"]
    assert isinstance(heading, dict)
    shape = "source_heading is not {text, pdf_page, printed_page, printed_articles}"

    for bad in (["[Fixture bracket]"], {**heading, "extra": 1}, {"text": "[Fixture bracket]"}):
        assert shape in module_problems(_refit({**module, "source_heading": bad}), OMITTED)
    assert module_problems(["not", "a", "record"], OMITTED) == ["the record is not a JSON object"]
    assert module_problems(None, OMITTED) == ["the record is not a JSON object"]
    unserialisable = {**module, "title": {"a", "set"}}  # no JSON form: no fingerprint at all
    assert "review_sha256 does not match" in module_problems(unserialisable, OMITTED)


def test_a_record_that_is_not_as_extracted_is_reported() -> None:
    module = _extract()[0][1]

    def problems(**changes: object) -> list[str]:
        altered = {**module, **changes}
        return module_problems({**altered, FINGERPRINT_FIELD: fingerprint(altered)}, OMITTED)

    assert problems(article_numbers=["14A", "14B"]) == [
        "article_numbers are not the printed, in force"
    ]
    assert problems(title="Saving fixture") == ["title is not the printed sub-heading"]
    assert problems(body="Invented text") == ["objective and body are not null"]
    assert problems(source_checksum="sha256:" + "0" * 64) == [
        "source_checksum is not the approved PDF"
    ]
    assert module_problems({k: v for k, v in module.items() if k != "topic"}, OMITTED) != []


def test_unexpected_pages_are_refused() -> None:
    with pytest.raises(ExtractionError, match="not as expected"):
        learn_modules(_page(), _records(), EXPECTED_SHA256, HEADINGS[:2], PART_TITLE)
    with pytest.raises(ExtractionError, match="Part title lines"):
        learn_modules(_page(), _records(), EXPECTED_SHA256, HEADINGS, ("PART Y",))
    with pytest.raises(ExtractionError, match="not the extracted ones"):
        learn_modules(_page(), _records(NUMBERS[:-1]), EXPECTED_SHA256, HEADINGS, PART_TITLE)

    page = _page()
    page[40].insert(3, _heading(675, "Fixture stray"))
    with pytest.raises(ExtractionError, match="no Article under them"):
        _extract(page)

    page = _page()
    page[40][0:3] = _article(700, "11")
    with pytest.raises(ExtractionError, match="before any heading"):
        _extract(page)


def test_a_heading_on_an_unexpected_page_fails_extraction() -> None:
    """ADR 0013's pages are checked during extraction, before anything is written."""
    pages = (37, 37, 40, 45, 45, 46, 47, 47, 50)  # the omitted heading is on 47 too
    groups = [
        HeadingGroup(text, page, printed)
        for (text, printed), page in zip(EXPECTED_HEADINGS, pages, strict=True)
    ]
    modules, _ = module_records(groups, EXPECTED_OMITTED, EXPECTED_SHA256)
    assert len(modules) == 8

    moved = [*groups[:2], HeadingGroup(groups[2].text, 41, groups[2].articles), *groups[3:]]
    with pytest.raises(ExtractionError, match="not \\(37, 37, 40, 45, 45, 46, 47, 50\\)"):
        module_records(moved, EXPECTED_OMITTED, EXPECTED_SHA256)

    with pytest.raises(ExtractionError, match="PDF pages \\(40, 40\\), not \\(40, 41\\)"):
        synthetic = [HeadingGroup(text, 40, printed) for text, printed in HEADINGS]
        module_records(synthetic, OMITTED, EXPECTED_SHA256, HEADINGS, (40, 41))


def test_altered_extra_or_reordered_headings_are_refused() -> None:
    renamed = _page()
    renamed[40][2] = _heading(680, "Fixture group renamed")
    with pytest.raises(ExtractionError, match="not as expected"):
        _extract(renamed)

    extra = _page()
    extra[40][7:7] = _article(626, "13A")  # a further Article under the first heading
    numbers = ("12", "13", "13A", "14", "14A", "14B")
    with pytest.raises(ExtractionError, match="not as expected"):
        learn_modules(extra, _records(numbers), EXPECTED_SHA256, HEADINGS, PART_TITLE)

    with pytest.raises(ExtractionError, match="not as expected"):
        learn_modules(_page(), _records(), EXPECTED_SHA256, HEADINGS[::-1], PART_TITLE)
    with pytest.raises(ExtractionError, match="not as expected"):
        relinked = (HEADINGS[0], HEADINGS[1], ("[Fixture bracket]", ("14B", "14A")))
        learn_modules(_page(), _records(), EXPECTED_SHA256, relinked, PART_TITLE)


def _extraction() -> Extraction:
    modules, unmapped = _extract()
    return Extraction(_records(), [], [], modules, unmapped)


def test_output_is_byte_identical_across_runs_and_described_by_its_manifest() -> None:
    articles = b"synthetic articles file\n"
    first_jsonl, first_entry = serialise_modules(EXPECTED_SHA256, _extraction(), articles)
    second_jsonl, second_entry = serialise_modules(EXPECTED_SHA256, _extraction(), articles)

    assert first_jsonl == second_jsonl and first_entry == second_entry
    output = first_entry["output"]
    assert isinstance(output, dict)
    assert output["records"] == 2 and output["relations"] == 3
    assert output["titles"] == ["Fixture group", "[Fixture bracket]"]
    assert output["not_linked"] == ["14", "14B"]
    assert output["verification"].startswith("none")
    derived = first_entry["derived_from"]
    assert isinstance(derived, dict)
    assert derived["path"].endswith("part_iii_articles.jsonl")


def test_the_command_writes_then_verifies_both_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "extract", lambda _pdf: (EXPECTED_SHA256, _extraction()))
    args = ["--pdf", "unused.pdf", "--out-dir", str(tmp_path)]

    assert cli.main(args) == 0
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest) == {MANIFEST_KEY, LEARN_MANIFEST_KEY}
    expected_jsonl, _ = serialise_modules(
        EXPECTED_SHA256, _extraction(), serialise(EXPECTED_SHA256, _extraction())[0]
    )
    assert (tmp_path / LEARN_OUTPUT_NAME).read_bytes() == expected_jsonl
    assert cli.main([*args, "--verify"]) == 0

    original = (tmp_path / LEARN_OUTPUT_NAME).read_bytes()
    (tmp_path / LEARN_OUTPUT_NAME).write_bytes(original.replace(b"Fixture group", b"Fixture grp"))
    assert cli.main([*args, "--verify"]) == 1

    (tmp_path / LEARN_OUTPUT_NAME).write_bytes(original)
    manifest[LEARN_MANIFEST_KEY]["output"]["relations"] = 4
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert cli.main([*args, "--verify"]) == 1
