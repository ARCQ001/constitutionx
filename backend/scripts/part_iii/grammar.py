"""The REQ-CNT-010 ``official_text`` grammar and the Part III record shape (ADR 0012, A3).

Used by the extractor before anything is written, by the tests that check the
committed extraction file in CI, and later by the loader. Each check returns
the problems it finds; an empty list means the text conforms:

- paragraphs, one per line, none empty, none with leading, trailing or doubled
  spaces, no control character but the line breaks, no private-use character
  (an unconverted Symbol glyph, H3);
- optionally a line ``---`` followed by notes ``[^n]: <text>``, numbered 1…k;
- every ``[^n]`` in the paragraphs has its note and every note is used, the
  markers first appearing in the order 1…k;
- italics balanced: an even number of ``_`` on every line.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping

NOTES_SEPARATOR = "\n---\n"
_MARKER = re.compile(r"\[\^(\d+)\]")
_NOTE = re.compile(r"^\[\^(\d+)\]: \S")
_NUMBER = re.compile(r"^[0-9]{1,3}[A-Z]{0,2}$")
_OPENING = re.compile(r"^(?:\[\^\d+\])*\[?([0-9]{1,3}[A-Z]{0,2})\. ")
_PRIVATE_USE = re.compile("[-]")
_CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f]")
RECORD_FIELDS = frozenset(
    {
        "number",
        "part",
        "chapter",
        "title",
        "official_text",
        "omitted",
        "source_pages",
        "text_sha256",
    }
)


def _line_problems(line: str, where: str) -> list[str]:
    problems: list[str] = []
    if not line:
        problems.append(f"{where}: empty line")
    if line != line.strip() or "  " in line:
        problems.append(f"{where}: stray spaces")
    if _PRIVATE_USE.search(line):
        problems.append(f"{where}: private-use character")
    if _CONTROL.search(line):
        problems.append(f"{where}: control character")
    if line.count("_") % 2:
        problems.append(f"{where}: unbalanced italics")
    return problems


def _note_problems(notes: list[str]) -> tuple[list[str], list[int]]:
    problems: list[str] = []
    numbers: list[int] = []
    for index, note in enumerate(notes, start=1):
        match = _NOTE.match(note)
        if match is None or int(match.group(1)) != index:
            problems.append(f"note {index}: not '[^{index}]: <text>'")
        else:
            numbers.append(index)
        problems += _line_problems(note, f"note {index}")
    return problems, numbers


def text_problems(text: str) -> list[str]:
    """Problems with an ``official_text``; none means it conforms to REQ-CNT-010."""
    body_text, separator, notes_text = text.partition(NOTES_SEPARATOR)
    paragraphs = body_text.split("\n")
    notes = notes_text.split("\n") if separator else []
    problems: list[str] = []
    for index, paragraph in enumerate(paragraphs, start=1):
        problems += _line_problems(paragraph, f"paragraph {index}")
        if paragraph == "---":
            problems.append(f"paragraph {index}: a stray '---'")
    note_problems, note_numbers = _note_problems(notes)
    problems += note_problems
    seen: list[int] = []
    for match in _MARKER.finditer(body_text):
        if int(match.group(1)) not in seen:
            seen.append(int(match.group(1)))
    if seen != list(range(1, len(seen) + 1)):
        problems.append("markers do not first appear in the order 1…k")
    if sorted(seen) != note_numbers:
        problems.append("markers and notes do not match one to one")
    return problems


def record_problems(
    record: Mapping[str, object], part: str = "III", chapter: str | None = None
) -> list[str]:
    """Problems with one extracted record: Part III by default (Part V, Chapter I passes its
    own ``part`` and ``chapter``)."""
    problems: list[str] = []
    if set(record) != RECORD_FIELDS:
        return [f"fields {sorted(record)} are not {sorted(RECORD_FIELDS)}"]
    number, title, text = record["number"], record["title"], record["official_text"]
    if not isinstance(number, str) or not _NUMBER.match(number):
        problems.append("number is not an Article number")
    if record["part"] != part or record["chapter"] != chapter:
        problems.append(f"part must be {part!r} and chapter {chapter!r}")
    if not isinstance(title, str) or not title or title != title.strip():
        problems.append("title is empty or padded")
    if not isinstance(text, str):
        return [*problems, "official_text is not text"]
    opening = _OPENING.match(text)
    if opening is None or opening.group(1) != number:
        problems.append("official_text does not open with its own number")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != record["text_sha256"]:
        problems.append("text_sha256 does not match official_text")
    return problems + [f"official_text {problem}" for problem in text_problems(text)]
