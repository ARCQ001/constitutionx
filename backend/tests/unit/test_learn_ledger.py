"""The Learn module review ledger, against the committed module records — ADR 0013 (A9, A10;
addendum R7), REQ-REV-002–005.

Every decision here is a synthetic fixture (``*@example.test``), never the Content
Reviewer's; ledgers are written to temporary files. No database is used.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.learn_artifact import read_learn_artifact
from scripts.part_iii.learn_ledger import (
    LearnLedgerEntry,
    LearnLedgerError,
    entry_problems,
    ledger_problems,
    read_learn_ledger,
)
from scripts.part_iii.source import LEARN_LEDGER_PATH

ARTIFACT = read_learn_artifact()
NOW = datetime(2026, 10, 11, 12, 0, 0, tzinfo=UTC)
APPROVED_SOURCE_SHA256 = "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b"
ALL_CHECKED = {
    "title_matches_printed_heading": True,
    "order_matches_print": True,
    "articles_match_printed_list": True,
    "source_and_empty_text_confirmed": True,
}


def decision(order_index: object = 7, **overrides: Any) -> dict[str, Any]:
    """A decision on a committed module; an ``order_index`` with no module (or not an
    integer) keeps module 7's other fields, so only the ``order_index`` is wrong."""
    by_order = ARTIFACT.by_order()
    known = type(order_index) is int and order_index in by_order
    module = by_order[order_index] if known else by_order[7]  # type: ignore[index]
    return {
        "order_index": order_index,
        "title": module.title,
        "review_sha256": module.review_sha256,
        "source_sha256": APPROVED_SOURCE_SHA256,
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-10-11T09:00:00Z",
        "decision": "approved",
        "notes": "Synthetic fixture: compared with the printed page.",
        "checks": dict(ALL_CHECKED),
        **overrides,
    }


def entry(order_index: object = 7, **overrides: Any) -> LearnLedgerEntry:
    return LearnLedgerEntry.model_validate(decision(order_index, **overrides))


def rejection(order_index: int = 7, **overrides: Any) -> LearnLedgerEntry:
    checks = dict(ALL_CHECKED) | {"articles_match_printed_list": False}
    fields = {"decision": "rejected", "checks": checks, "reviewed_at": "2026-10-11T08:00:00Z"}
    return entry(order_index, **(fields | overrides))


def _ledger(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def _line(order_index: int = 7, **overrides: Any) -> str:
    return entry(order_index, **overrides).model_dump_json()


# --------------------------------------------------------------- reading the ledger


def test_no_ledger_yet_means_no_decisions(tmp_path: Path) -> None:
    """Commit 3 adds no ledger: an absent or empty ledger has no decisions, and checks clean."""
    assert read_learn_ledger(tmp_path / "absent.jsonl") == []
    assert read_learn_ledger(_ledger(tmp_path)) == []
    assert read_learn_ledger(LEARN_LEDGER_PATH) == []
    assert ledger_problems([], ARTIFACT, NOW) == []


def test_a_well_formed_ledger_is_read_in_order(tmp_path: Path) -> None:
    path = _ledger(tmp_path, _line(1), rejection().model_dump_json(), _line(7))

    entries = read_learn_ledger(path)

    assert [(item.order_index, item.decision) for item in entries] == [
        (1, "approved"),
        (7, "rejected"),
        (7, "approved"),
    ]


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"order_index": True}, "order_index"),
        ({"order_index": 7.0}, "order_index"),
        ({"order_index": "7"}, "order_index"),
        ({"order_index": 0}, "order_index"),
        ({"review_sha256": "ABC"}, "review_sha256"),
        ({"review_sha256": "A" * 64}, "review_sha256"),
        ({"source_sha256": "0" * 63}, "source_sha256"),
        ({"reviewer_email": "not-an-email"}, "reviewer_email"),
        ({"reviewed_at": "2026-10-11 09:00:00"}, "reviewed_at"),
        ({"reviewed_at": "2026-13-40T99:99:99Z"}, "reviewed_at"),
        ({"decision": "maybe"}, "decision"),
        ({"notes": "   "}, "notes"),
        ({"title": ""}, "title"),
        (
            {"checks": dict(ALL_CHECKED) | {"order_matches_print": "true"}},
            "checks.order_matches_print",
        ),
        ({"checks": {"title_matches_printed_heading": True}}, "checks.order_matches_print"),
        ({"checks": dict(ALL_CHECKED) | {"extra": True}}, "checks.extra"),
        ({"extra": 1}, "extra"),
    ],
)
def test_a_malformed_decision_is_refused_by_line_and_field(
    tmp_path: Path, overrides: dict[str, Any], field: str
) -> None:
    path = _ledger(tmp_path, _line(1), json.dumps(decision(**overrides)))

    with pytest.raises(LearnLedgerError, match=rf"module ledger line 2: invalid .*'{field}'"):
        read_learn_ledger(path)


def test_a_missing_field_or_a_line_that_is_not_json_is_refused(tmp_path: Path) -> None:
    without_notes = {key: value for key, value in decision().items() if key != "notes"}
    with pytest.raises(LearnLedgerError, match=r"line 1: invalid \['notes'\]"):
        read_learn_ledger(_ledger(tmp_path, json.dumps(without_notes)))
    with pytest.raises(LearnLedgerError, match="line 2: invalid"):
        read_learn_ledger(_ledger(tmp_path, _line(1), "{not json"))
    with pytest.raises(LearnLedgerError, match="line 1: invalid"):
        read_learn_ledger(_ledger(tmp_path, '["a list"]'))


def test_a_blank_line_is_refused_so_line_numbers_stay_exact(tmp_path: Path) -> None:
    with pytest.raises(LearnLedgerError, match="line 2: blank"):
        read_learn_ledger(_ledger(tmp_path, _line(1), "", _line(2)))


def test_a_ledger_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "learn_modules.jsonl"
    path.write_bytes(b"\xff\xfe" + _line(1).encode("utf-8") + b"\n")

    with pytest.raises(LearnLedgerError, match="UTF-8"):
        read_learn_ledger(path)


# --------------------------------------------------------- one decision vs the records


def test_decisions_bound_to_the_committed_records_are_valid() -> None:
    for order_index in range(1, 9):
        assert entry_problems(entry(order_index), ARTIFACT, NOW) == []
    assert entry_problems(rejection(), ARTIFACT, NOW) == []  # a rejection may leave checks unmet


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"order_index": 9}, "no Learn module 9 in the committed records"),
        ({"title": "Saving of Certain Laws"}, "the title is not module 7's printed sub-heading"),
        ({"review_sha256": "0" * 64}, "stale: the module record has changed"),
        ({"source_sha256": "1" * 64}, "the source fingerprint is not the approved PDF's"),
        (
            {"checks": dict(ALL_CHECKED) | {"source_and_empty_text_confirmed": False}},
            "an approval needs every check confirmed",
        ),
        ({"reviewed_at": "2026-10-11T12:00:01Z"}, "reviewed_at is in the future"),
    ],
)
def test_a_decision_that_does_not_match_is_refused(overrides: dict[str, Any], problem: str) -> None:
    problems = entry_problems(entry(**overrides), ARTIFACT, NOW)

    assert any(found.startswith(problem) for found in problems), problems


def test_a_decision_on_another_modules_fingerprint_is_stale() -> None:
    """The fingerprint binds the decision to one record: module 8's is not module 7's."""
    borrowed = entry(7, review_sha256=ARTIFACT.by_order()[8].review_sha256)

    assert entry_problems(borrowed, ARTIFACT, NOW) == [
        "stale: the module record has changed since this decision (A10)"
    ]


# --------------------------------------------------------- the ledger as a whole (R7)


def test_one_approval_per_module_and_a_rejection_then_an_approval_are_valid() -> None:
    entries = [entry(order_index) for order_index in range(1, 7)]
    entries += [rejection(7), entry(7), entry(8)]

    assert ledger_problems(entries, ARTIFACT, NOW) == []


@pytest.mark.parametrize(
    ("entries", "problem"),
    [
        ([entry(7), entry(7)], "line 2 (module 7): repeats the decision on line 1 (R7)"),
        (
            [entry(7), entry(7, reviewed_at="2026-10-11T10:00:00Z")],
            "line 2 (module 7): a decision after the module's approval on line 1 (R7)",
        ),
        (
            [entry(7), rejection(7, reviewed_at="2026-10-11T10:00:00Z")],
            "line 2 (module 7): a decision after the module's approval on line 1 (R7)",
        ),
        (
            [rejection(7), rejection(7, reviewed_at="2026-10-11T08:30:00Z")],
            "line 2 (module 7): a repeated rejection; the module was rejected on line 1 (R7)",
        ),
        (
            [rejection(7, reviewed_at="2026-10-11T09:00:00Z"), entry(7)],
            "line 2 (module 7): the approval is not reviewed after the rejection on line 1 (R7)",
        ),
        (
            [rejection(7), entry(7, reviewed_at="2026-10-11T07:00:00Z")],
            "line 2 (module 7): the approval is not reviewed after the rejection on line 1 (R7)",
        ),
        (
            [rejection(7), entry(7, reviewed_at="2026-10-11T10:00:00Z"), entry(7)],
            "line 3 (module 7): a decision after the module's approval on line 2 (R7)",
        ),
    ],
)
def test_repeated_or_conflicting_decisions_are_refused(
    entries: list[LearnLedgerEntry], problem: str
) -> None:
    assert problem in ledger_problems(entries, ARTIFACT, NOW)


def test_an_approval_of_a_different_record_than_the_one_rejected_is_refused() -> None:
    """R7: rejected then approved only while the fingerprint still matches."""
    stale_rejection = rejection(7, review_sha256="0" * 64)

    problems = ledger_problems([stale_rejection, entry(7)], ARTIFACT, NOW)

    assert "line 1 (module 7): stale: the module record has changed since this decision (A10)" in (
        problems
    )
    assert "line 2 (module 7): the approval is not of the record rejected on line 1 (R7)" in (
        problems
    )


def test_decisions_on_different_modules_are_independent() -> None:
    entries = [rejection(1), rejection(2), entry(2), entry(1)]

    assert ledger_problems(entries, ARTIFACT, NOW) == []


def test_every_problem_names_its_line() -> None:
    entries = [entry(1), entry(9), entry(7, review_sha256="0" * 64), entry(1)]

    problems = ledger_problems(entries, ARTIFACT, NOW)

    assert problems == [
        "line 2 (module 9): no Learn module 9 in the committed records",
        "line 3 (module 7): stale: the module record has changed since this decision (A10)",
        "line 4 (module 1): repeats the decision on line 1 (R7)",
    ]


# --------------------------------------------------------------------- identity


def test_a_decision_has_a_stable_identity_and_a_learn_tag() -> None:
    first, second = entry(), entry()

    assert first.entry_id == second.entry_id and len(first.entry_id) == 16
    assert first.tag == f"[learn-ledger:{first.entry_id}]"
    assert entry(notes="Other synthetic notes.").entry_id != first.entry_id
    assert first.reviewed == datetime(2026, 10, 11, 9, 0, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="frozen"):
        first.decision = "rejected"
