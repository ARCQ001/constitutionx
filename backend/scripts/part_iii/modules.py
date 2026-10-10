"""Learn modules from the printed Part III sub-headings (ADR 0013, A1–A4, A7–A10; REQ-ING-008).

The body of Part III prints its Articles under centred sub-headings, after the
Part title lines ``PART III`` and ``FUNDAMENTAL RIGHTS``. Each titled
sub-heading becomes one module record, in printed order, titled exactly as
printed, brackets included (A2). The omitted sub-heading ``* * * *`` has no
title and is no module; its Article is recorded as unmapped (A1).

A record keeps what the source prints apart from what the database will link:

- ``source_heading`` is the heading as printed: its text, its page and every
  Article printed under it, omitted ones included;
- ``article_numbers`` is the ordered mapping a later load turns into
  ``(learning_module, explains, article)`` relations (A7): the printed
  Articles less those the extraction marks omitted (A8).

``objective`` and ``body`` are null: nothing explanatory is written (P3).
``source_checksum`` names the approved PDF the way ``content_source.checksum``
does; the database row id is resolved at load time, never invented here (P1).
``review_sha256`` is the fingerprint a review decision is bound to (A10): the
SHA-256 of the record's canonical JSON without that field, so any change to
the record or its Article mapping voids an existing review. Nothing is marked
verified (A9).

The checks (``module_problems``, ``modules_problems``) take whatever a file
holds and report what is wrong with it, never raising: every value's type is
checked before it is compared or used in arithmetic, so a boolean or a float is
never taken for an integer, and an Article number is text in the repository's
form.

No third-party import: the checks run in CI, which installs no extraction
dependency.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TypeGuard

from scripts.part_iii.articles import EXPECTED_OMITTED, PRINTED_PAGE_OFFSET, article_number
from scripts.part_iii.pages import Block, ExtractionError
from scripts.part_iii.source import EXPECTED_SHA256

TOPIC = "Fundamental Rights"
PART_TITLE = ("PART III", "FUNDAMENTAL RIGHTS")
OMITTED_HEADING = "* * * *"
SOURCE_CHECKSUM = f"sha256:{EXPECTED_SHA256}"
FINGERPRINT_FIELD = "review_sha256"
#: The approved PDF's Part III pages (ADR 0012), first and last inclusive.
PART_III_PDF_PAGES = (37, 51)
#: An Article number as the repository writes it (REQ-CNT-010 grammar; §9.8 ``number`` filter).
ARTICLE_NUMBER = re.compile(r"^[0-9]{1,3}[A-Z]{0,2}$")
HEADING_FIELDS = frozenset({"text", "pdf_page", "printed_page", "printed_articles"})

#: The printed sub-headings and the Articles printed under each, in order (ADR 0013).
EXPECTED_HEADINGS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("General", ("12", "13")),
    ("Right to Equality", ("14", "15", "16", "17", "18")),
    ("Right to Freedom", ("19", "20", "21", "21A", "22")),
    ("Right against Exploitation", ("23", "24")),
    ("Right to Freedom of Religion", ("25", "26", "27", "28")),
    ("Cultural and Educational Rights", ("29", "30")),
    (OMITTED_HEADING, ("31",)),
    ("[Saving of Certain Laws]", ("31A", "31B", "31C", "31D")),
    ("Right to Constitutional Remedies", ("32", "32A", "33", "34", "35")),
)
#: The PDF page each titled sub-heading is printed on, in order (ADR 0013, source findings).
EXPECTED_HEADING_PAGES = (37, 37, 40, 45, 45, 46, 47, 50)
#: The modules and their linked Articles: titled headings, omitted Articles left out (A1, A8).
EXPECTED_MODULES: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
    (title, tuple(number for number in printed if number not in EXPECTED_OMITTED))
    for title, printed in EXPECTED_HEADINGS
    if title != OMITTED_HEADING
)
MODULE_FIELDS = frozenset(
    {
        "order_index",
        "title",
        "topic",
        "objective",
        "body",
        "source_checksum",
        "source_heading",
        "article_numbers",
        FINGERPRINT_FIELD,
    }
)


@dataclass(frozen=True, slots=True)
class HeadingGroup:
    """A printed sub-heading, its PDF page and the Articles printed under it."""

    text: str
    page: int
    articles: tuple[str, ...]


def group_by_heading(
    blocks: Sequence[Block], part_title: Sequence[str] = PART_TITLE
) -> list[HeadingGroup]:
    """The sub-headings after the Part title lines, each with its Articles in order."""
    found: list[tuple[str, int, list[str]]] = []
    for block in blocks:
        if block.heading:
            line = block.lines[0]
            found.append((line.plain, line.page, []))
        elif (number := article_number(block.lines)) is not None:
            if not found:
                raise ExtractionError(f"Article {number} comes before any heading")
            found[-1][2].append(number)
    leading = found[: len(part_title)]
    if tuple(text for text, _, _ in leading) != tuple(part_title) or any(
        articles for _, _, articles in leading
    ):
        raise ExtractionError(f"the Part title lines are not {tuple(part_title)}")
    groups = [
        HeadingGroup(text, page, tuple(arts)) for text, page, arts in found[len(part_title) :]
    ]
    if empty := [group.text for group in groups if not group.articles]:
        raise ExtractionError(f"sub-headings with no Article under them: {empty}")
    return groups


def fingerprint(record: Mapping[str, object]) -> str:
    """The review fingerprint: SHA-256 of the canonical record without the fingerprint (A10)."""
    content = {key: value for key, value in record.items() if key != FINGERPRINT_FIELD}
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def module_record(
    order_index: int, group: HeadingGroup, omitted: frozenset[str], source_sha256: str
) -> dict[str, object]:
    record: dict[str, object] = {
        "order_index": order_index,
        "title": group.text,
        "topic": TOPIC,
        "objective": None,
        "body": None,
        "source_checksum": f"sha256:{source_sha256}",
        "source_heading": {
            "text": group.text,
            "pdf_page": group.page,
            "printed_page": group.page - PRINTED_PAGE_OFFSET,
            "printed_articles": list(group.articles),
        },
        "article_numbers": [number for number in group.articles if number not in omitted],
    }
    return {**record, FINGERPRINT_FIELD: fingerprint(record)}


def module_records(
    groups: Sequence[HeadingGroup],
    omitted: frozenset[str],
    source_sha256: str,
    expected: Sequence[tuple[str, tuple[str, ...]]] = EXPECTED_HEADINGS,
    expected_pages: Sequence[int] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The module records and the unmapped omitted heading; fails unless as expected.

    The titled sub-headings must also be on ``expected_pages``: by default, when
    the headings are ADR 0013's, the pages ADR 0013 records for them. Nothing is
    returned, so nothing is written, if a heading is on any other page.
    """
    printed = tuple((group.text, group.articles) for group in groups)
    if printed != tuple(expected):
        raise ExtractionError(f"sub-headings and their Articles {printed} are not as expected")
    if expected_pages is None and printed == EXPECTED_HEADINGS:
        expected_pages = EXPECTED_HEADING_PAGES
    pages = tuple(group.page for group in groups if group.text != OMITTED_HEADING)
    if expected_pages is not None and pages != tuple(expected_pages):
        raise ExtractionError(f"sub-headings on PDF pages {pages}, not {tuple(expected_pages)}")
    modules: list[dict[str, object]] = []
    unmapped: list[dict[str, object]] = []
    for group in groups:
        if group.text == OMITTED_HEADING:
            unmapped.append(
                {
                    "heading": group.text,
                    "pdf_page": group.page,
                    "printed_page": group.page - PRINTED_PAGE_OFFSET,
                    "articles": list(group.articles),
                    "reason": "omitted sub-heading, no title: no module (ADR 0013, A1)",
                }
            )
            continue
        modules.append(module_record(len(modules) + 1, group, omitted, source_sha256))
    return modules, unmapped


def _is_int(value: object) -> TypeGuard[int]:
    """A true integer: ``True`` and ``1.0`` are not."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_numbers(value: object) -> TypeGuard[list[str]]:
    """A list of distinct Article numbers, each text in the repository's form."""
    return (
        isinstance(value, list)
        and all(isinstance(number, str) and ARTICLE_NUMBER.match(number) for number in value)
        and len(set(value)) == len(value)
    )


def _heading_problems(heading: object) -> list[str]:
    if not isinstance(heading, dict) or set(heading) != HEADING_FIELDS:
        return ["source_heading is not {text, pdf_page, printed_page, printed_articles}"]
    first, last = PART_III_PDF_PAGES
    text, pdf_page, printed_page = heading["text"], heading["pdf_page"], heading["printed_page"]
    problems: list[str] = []
    if not isinstance(text, str) or not text or text != text.strip():
        problems.append("source_heading.text is not unpadded, non-empty text")
    if not _is_int(pdf_page) or not first <= pdf_page <= last:
        problems.append(f"source_heading.pdf_page is not an integer from {first} to {last}")
    elif not _is_int(printed_page) or printed_page != pdf_page - PRINTED_PAGE_OFFSET:
        problems.append(
            f"source_heading.printed_page is not the integer pdf_page - {PRINTED_PAGE_OFFSET}"
        )
    if not _is_numbers(heading["printed_articles"]) or not heading["printed_articles"]:
        problems.append("source_heading.printed_articles is not a list of distinct Article numbers")
    return problems


def _field_problems(record: Mapping[str, object]) -> list[str]:
    order_index, title, heading = record["order_index"], record["title"], record["source_heading"]
    problems: list[str] = []
    if not _is_int(order_index) or order_index < 1:
        problems.append("order_index is not a positive integer")
    if not isinstance(title, str) or not title:
        problems.append("title is not non-empty text")
    elif title == OMITTED_HEADING:
        problems.append("the omitted sub-heading is no module")
    elif isinstance(heading, dict) and title != heading.get("text"):
        problems.append("title is not the printed sub-heading")
    if not isinstance(record["topic"], str) or record["topic"] != TOPIC:
        problems.append(f"topic is not {TOPIC!r}")
    if record["objective"] is not None or record["body"] is not None:
        problems.append("objective and body are not null")
    if (
        not isinstance(record["source_checksum"], str)
        or record["source_checksum"] != SOURCE_CHECKSUM
    ):
        problems.append("source_checksum is not the approved PDF")
    return problems


def _link_problems(record: Mapping[str, object], omitted: frozenset[str]) -> list[str]:
    links, heading = record["article_numbers"], record["source_heading"]
    if not _is_numbers(links):
        return ["article_numbers is not a list of distinct Article numbers"]
    if not isinstance(heading, dict) or not _is_numbers(heading.get("printed_articles")):
        return []  # reported by _heading_problems
    if links != [number for number in heading["printed_articles"] if number not in omitted]:
        return ["article_numbers are not the printed, in force"]
    return []


def module_problems(record: object, omitted: frozenset[str] = EXPECTED_OMITTED) -> list[str]:
    """Problems with one module record; none means it is as the extraction writes it.

    Never raises: a malformed record, of any shape or type, is reported.
    """
    if not isinstance(record, dict):
        return ["the record is not a JSON object"]
    if set(record) != MODULE_FIELDS:
        return [f"fields {sorted(map(str, record))} are not {sorted(MODULE_FIELDS)}"]
    problems = [
        *_heading_problems(record["source_heading"]),
        *_field_problems(record),
        *_link_problems(record, omitted),
    ]
    try:
        matches = record[FINGERPRINT_FIELD] == fingerprint(record)
    except (TypeError, ValueError):
        matches = False
    if not matches:
        problems.append("review_sha256 does not match")
    return problems


def _linked(record: Mapping[str, object]) -> tuple[str, ...]:
    numbers = record.get("article_numbers")
    return tuple(numbers) if _is_numbers(numbers) else ()


def _printed(record: Mapping[str, object]) -> tuple[object, tuple[str, ...]]:
    heading = record.get("source_heading")
    if not isinstance(heading, dict) or not _is_numbers(heading.get("printed_articles")):
        return (None, ())
    return heading.get("text"), tuple(heading["printed_articles"])


def _page(record: Mapping[str, object]) -> int | None:
    heading = record.get("source_heading")
    page = heading.get("pdf_page") if isinstance(heading, dict) else None
    return page if _is_int(page) else None


def modules_problems(records: Sequence[object]) -> list[str]:
    """Problems with the whole set: exactly the eight expected modules and 27 links (A4, A8).

    Never raises: a malformed record is reported, never used.
    """
    problems = [
        f"record {index}: {problem}"
        for index, record in enumerate(records, start=1)
        for problem in module_problems(record)
    ]
    objects = [record for record in records if isinstance(record, dict)]
    found = tuple((record.get("title"), _linked(record)) for record in objects)
    if len(objects) != len(records) or found != EXPECTED_MODULES:
        problems.append("the modules and their Articles are not the expected eight")
    titled = tuple(row for row in EXPECTED_HEADINGS if row[0] != OMITTED_HEADING)
    if tuple(_printed(record) for record in objects) != titled:
        problems.append("the printed sub-headings and their Articles are not as the source prints")
    if tuple(_page(record) for record in objects) != EXPECTED_HEADING_PAGES:
        problems.append("the sub-headings are not on the pages the source prints them")
    orders = [record.get("order_index") for record in objects]
    if not all(_is_int(order) for order in orders) or orders != list(range(1, len(records) + 1)):
        problems.append("order_index is not the integers 1…n in printed order")
    linked = {number for _, numbers in found for number in numbers}
    if linked & EXPECTED_OMITTED:
        problems.append(f"omitted Articles are linked: {sorted(linked & EXPECTED_OMITTED)}")
    return problems
