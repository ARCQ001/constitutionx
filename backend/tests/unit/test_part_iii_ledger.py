"""The Part III review ledger, the committed extraction and the review sheet, without a
database — ADR 0012 (A5; OA16, OA17), REQ-CNT-011, REQ-REV-003/004.

Every decision built here is a synthetic test decision by a fixture account
(``reviewer@example.test``); none is the Content Reviewer's, and none is
written to the committed ledger, which holds only the Content Reviewer's.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.ledger import (
    LedgerEntry,
    LedgerError,
    entry_problems,
    ledger_problems,
    read_ledger,
)
from scripts.part_iii.source import (
    EXPECTED_SHA256,
    LEDGER_PATH,
    MANIFEST_NAME,
    OUTPUT_NAME,
    PROCESSED_DIR,
)
from scripts.part_iii_review_sheet import SHEET_PATH, render_sheet

NOW = datetime(2026, 10, 3, 12, 0, 0, tzinfo=UTC)
ARTIFACT = read_artifact()
ARTICLE = ARTIFACT.by_number()["21A"]


def decision(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "article": ARTICLE.number,
        "text_sha256": ARTICLE.text_sha256,
        "source_sha256": EXPECTED_SHA256,
        "printed_pages": list(ARTICLE.printed_pages),
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-10-03T10:00:00Z",
        "decision": "approved",
        "notes": "Fixture decision for a test.",
        "checks": {
            "matches_printed_text": True,
            "number_and_title_correct": True,
            "nothing_added_or_left_out": True,
        },
    }
    return {**data, **overrides}


def entry(**overrides: Any) -> LedgerEntry:
    return LedgerEntry.model_validate(decision(**overrides))


# --------------------------------------------------------------- the committed files


def test_the_committed_ledger_is_one_valid_approval_per_record() -> None:
    """The Content Reviewer's decisions (OA1, OA16): one per Part III record, in
    order, by one reviewer, each bound to the committed text and source (OA17)."""
    entries = read_ledger(LEDGER_PATH)

    assert [entry.article for entry in entries] == [a.number for a in ARTIFACT.articles]
    assert {entry.decision for entry in entries} == {"approved"}
    assert len({entry.reviewer_email for entry in entries}) == 1
    assert ledger_problems(entries, ARTIFACT, datetime.now(UTC)) == []


def test_the_review_sheet_is_current_and_records_no_decision() -> None:
    sheet = SHEET_PATH.read_text(encoding="utf-8")

    assert sheet == render_sheet()
    assert sheet.count("## Article ") == 30
    assert sheet.count('"decision": "<approved|rejected>"') == 30
    assert sheet.count('"reviewer_email": "<your app account email>"') == 30
    assert "[x]" not in sheet


def test_a_template_line_pasted_unchanged_is_refused(tmp_path: Path) -> None:
    template = next(line for line in render_sheet().splitlines() if line.startswith('{"article"'))
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(template + "\n", encoding="utf-8")

    with pytest.raises(LedgerError, match="ledger line 1"):
        read_ledger(ledger)


def _copy_processed(tmp_path: Path) -> Path:
    for name in (OUTPUT_NAME, MANIFEST_NAME):
        shutil.copy(PROCESSED_DIR / name, tmp_path / name)
    return tmp_path


def test_a_tampered_extraction_file_is_refused(tmp_path: Path) -> None:
    directory = _copy_processed(tmp_path)
    jsonl = directory / OUTPUT_NAME
    jsonl.write_bytes(jsonl.read_bytes().replace(b"Definition", b"Definitions", 1))

    with pytest.raises(ArtifactError, match="manifest checksum"):
        read_artifact(directory)


def test_a_manifest_naming_another_source_is_refused(tmp_path: Path) -> None:
    directory = _copy_processed(tmp_path)
    manifest = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))
    manifest["part_iii_articles"]["source"]["sha256"] = "0" * 64
    (directory / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ArtifactError, match="approved PDF"):
        read_artifact(directory)


# --------------------------------------------------------------------- the ledger


def test_a_decision_bound_to_the_current_text_is_valid() -> None:
    assert entry_problems(entry(), ARTIFACT, NOW) == []
    assert (
        entry_problems(
            entry(
                decision="rejected", checks=decision()["checks"] | {"matches_printed_text": False}
            ),
            ARTIFACT,
            NOW,
        )
        == []
    )


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"text_sha256": "a" * 64}, "stale"),
        ({"source_sha256": "b" * 64}, "approved PDF"),
        ({"printed_pages": [10, 10]}, "printed pages are [11, 11]"),
        (
            {
                "checks": {
                    "matches_printed_text": True,
                    "number_and_title_correct": False,
                    "nothing_added_or_left_out": True,
                }
            },
            "every check",
        ),
        ({"reviewed_at": "2026-10-04T00:00:00Z"}, "future"),
        ({"article": "36"}, "no such Part III Article"),
    ],
    ids=[
        "stale-text",
        "other-source",
        "wrong-pages",
        "unchecked-approval",
        "future",
        "unknown-article",
    ],
)
def test_a_decision_that_does_not_match_is_refused(overrides: dict[str, Any], problem: str) -> None:
    problems = entry_problems(entry(**overrides), ARTIFACT, NOW)

    assert any(problem in found for found in problems), problems


def test_a_changed_text_makes_every_earlier_decision_stale() -> None:
    """OA17: the decision names the fingerprint of the text reviewed, nothing else."""
    altered = ARTICLE.official_text.replace("free and compulsory", "free, compulsory")
    import hashlib

    stale = entry(text_sha256=hashlib.sha256(altered.encode("utf-8")).hexdigest())

    assert ledger_problems([entry(), stale], ARTIFACT, NOW) == [
        "entry 2 (Article 21A): stale: the Article text has changed since this decision"
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        {"notes": "   "},
        {"decision": "maybe"},
        {"reviewed_at": "2026-10-03 10:00"},
        {"reviewer_email": "not-an-email"},
        {"extra": "field"},
        {
            "checks": {
                "matches_printed_text": "yes",
                "number_and_title_correct": True,
                "nothing_added_or_left_out": True,
            }
        },
    ],
    ids=["blank-notes", "decision", "time-format", "email", "extra-field", "non-boolean-check"],
)
def test_malformed_lines_are_refused_by_line_number(
    tmp_path: Path, overrides: dict[str, Any]
) -> None:
    ledger = tmp_path / "ledger.jsonl"
    lines = [json.dumps(decision()), json.dumps(decision(**overrides))]
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(LedgerError, match="ledger line 2"):
        read_ledger(ledger)


def test_a_decision_has_a_stable_identity_and_tag() -> None:
    assert entry().entry_id == entry().entry_id
    assert entry().entry_id != entry(notes="Another fixture note.").entry_id
    assert entry().tag == f"[ledger:{entry().entry_id}]"
    assert entry().reviewed == datetime(2026, 10, 3, 10, 0, 0, tzinfo=UTC)
