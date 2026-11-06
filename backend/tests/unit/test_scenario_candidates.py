"""Scenario candidate checks and review fingerprints (D7; REQ-REV-005). No database."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.part_iii.artifact import read_artifact
from scripts.scenario.candidates import CANDIDATES_PATH, CandidateError, read_candidates

PART_III = read_artifact()
COMMITTED: dict[str, Any] = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))


def write(tmp_path: Path, change: Any) -> Path:
    data = json.loads(json.dumps(COMMITTED))
    change(data["scenarios"][0])
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_committed_drafts_pass_and_fingerprint_deterministically() -> None:
    first = read_candidates(PART_III)
    assert first.by_key()["scn-arrest-article-22"].review_sha256 == (
        read_candidates(PART_III).by_key()["scn-arrest-article-22"].review_sha256
    )


def _quote(s: Any) -> None:
    s["rules"][0]["quotes"] = ["No person who is arrested shall be detained for ever"]


def _two_refs(s: Any) -> None:
    s["rules"][0]["references"].append(s["rules"][2]["references"][0])


def _undeclared(s: Any) -> None:
    s["rules"][0]["condition"]["all"].append({"fact": "nationality", "op": "eq", "value": "x"})


def _page(s: Any) -> None:
    s["rules"][0]["references"][0]["pdf_page"] = 30


def _conditional(s: Any) -> None:
    s["rules"][0]["status"] = "conditional"


def _conditions_on_prohibited(s: Any) -> None:
    s["rules"][0]["conditions_needed"] = ["A magistrate's order"]


def _loose(s: Any) -> None:
    s["rules"][0]["required_facts"].append("magistrate_authorised")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_quote, "quote not verbatim"),
        (_two_refs, "exactly one reference"),
        (_undeclared, "undeclared facts"),
        (_page, "outside"),
        (_loose, "never uses"),
        (_conditional, "must state the conditions_needed"),
        (_conditions_on_prohibited, "only a conditional rule"),
    ],
)
def test_a_bad_draft_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(CandidateError, match=message):
        read_candidates(PART_III, write(tmp_path, change))


def test_any_edit_changes_the_fingerprint(tmp_path: Path) -> None:
    def edit(s: Any) -> None:
        s["rules"][0]["explanation"] += " "

    committed = read_candidates(PART_III).scenarios[0].review_sha256
    edited = read_candidates(PART_III, write(tmp_path, edit)).scenarios[0].review_sha256
    assert edited != committed


def test_a_conditional_rule_with_its_conditions_is_accepted(tmp_path: Path) -> None:
    def edit(s: Any) -> None:
        s["rules"][0]["status"] = "conditional"
        s["rules"][0]["conditions_needed"] = ["The grounds are communicated as soon as may be"]

    rule = read_candidates(PART_III, write(tmp_path, edit)).scenarios[0].scenario.rules[0]
    assert rule.stored_explanation().endswith(
        "Conditions or approvals needed: The grounds are communicated as soon as may be."
    )


def test_the_committed_fingerprint_is_unchanged_by_the_optional_field() -> None:
    assert read_candidates(PART_III).scenarios[0].review_sha256 == (
        "c54a28e53c6658984aa19f89b6c5bf2b46ca6148c3167797020a3ee4c60ad4cc"
    )
