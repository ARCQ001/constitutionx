"""Transcribing the owner's chat decisions (dry runs only: no committed ledger is written)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import record_owner_decision as tool
from scripts.scenario import ledger as scenario_ledger

SCENARIO_CHECKS = list(tool.CHECKS["scenario"])


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = tool.main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_an_approval_without_every_confirmed_check_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _, err = run(
        capsys,
        "scenario", "scn-pm-first-weeks", "approved",
        "--reviewer", "owner@example.test", "--quote", "approve",
        "--confirmed", SCENARIO_CHECKS[0], "--dry-run",
    )  # fmt: skip
    assert code == 1 and "confirm every check" in err


def test_a_line_carries_the_quote_and_the_current_fingerprint(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # an empty ledger: the committed one may already hold the owner's decision for this key,
    # and a second decision after an approval is refused
    monkeypatch.setattr(scenario_ledger, "LEDGER_PATH", tmp_path / "scenario.jsonl")
    code, out, _ = run(
        capsys,
        "scenario", "scn-pm-first-weeks", "approved",
        "--reviewer", "owner@example.test", "--quote", "all four checks done",
        "--confirmed", *SCENARIO_CHECKS, "--dry-run",
    )  # fmt: skip
    line = json.loads(out)
    assert code == 0 and all(line["checks"].values())
    assert "chat message of" in line["notes"] and '"all four checks done"' in line["notes"]
    assert len(line["review_sha256"]) == 64


def test_a_rejection_records_no_check_as_confirmed(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys,
        "lesson", "lesson-right-to-freedom", "changes_requested",
        "--reviewer", "owner@example.test", "--quote", "please change", "--dry-run",
    )  # fmt: skip
    assert code == 0 and not any(json.loads(out)["checks"].values())


def test_unknown_keys_and_checks_are_refused(capsys: pytest.CaptureFixture[str]) -> None:
    base = ["--reviewer", "o@example.test", "--quote", "x", "--dry-run"]
    assert run(capsys, "scenario", "no-such", "rejected", *base)[0] == 1
    made_up = ["scenario", "scn-pm-first-weeks", "rejected", "--confirmed", "made_up"]
    assert run(capsys, *made_up, *base)[0] == 1


def test_a_constitution_batch_binds_each_record_to_its_current_fingerprints(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from scripts.constitution.load import read_corpus
    from scripts.constitution.review import record_review_sha256

    code, out, _ = run(
        capsys,
        "constitution_text", "preamble,part:I,article:2A", "approved",
        "--reviewer", "owner@example.test", "--quote", "B1 texts approved",
        "--confirmed", *tool.CHECKS["constitution_text"], "--dry-run",
    )  # fmt: skip
    lines = [json.loads(line) for line in out.splitlines()]
    records = {r["key"]: r for r in read_corpus().records}
    assert code == 0 and [line["key"] for line in lines] == ["preamble", "part:I", "article:2A"]
    for line in lines:
        record = records[line["key"]]
        assert line["text_sha256"] == record["text_sha256"]
        assert line["review_sha256"] == record_review_sha256(record)


def test_a_constitution_layout_needs_a_structured_record(
    capsys: pytest.CaptureFixture[str],
) -> None:
    checks = tool.CHECKS["constitution_layout"]
    base = ["--reviewer", "o@example.test", "--quote", "x", "--confirmed", *checks, "--dry-run"]
    code, _, err = run(capsys, "constitution_layout", "preamble", "approved", *base)
    assert code == 1 and "no layout" in err
    code, out, _ = run(capsys, "constitution_layout", "article:60", "approved", *base)
    assert code == 0 and json.loads(out)["target"] == "layout"


def test_an_amendment_act_line_binds_its_version_and_its_own_official_file(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from scripts.amendments import ledger as acts_ledger

    monkeypatch.setattr(acts_ledger, "LEDGER_PATH", tmp_path / "amendment_acts.jsonl")
    checks = tool.CHECKS["amendment_act"]
    base = ["--reviewer", "o@example.test", "--quote", "x", "--confirmed", *checks, "--dry-run"]
    code, out, _ = run(capsys, "amendment_act", "94,96", "approved", *base)
    lines = [json.loads(line) for line in out.splitlines()]
    records = acts_ledger.read_extraction()
    assert code == 0 and [line["act_number"] for line in lines] == [94, 96]
    for line in lines:
        record = records[line["act_number"]]
        assert line["review_sha256"] == acts_ledger.review_fingerprint(record)
        assert line["file_sha256"] == record["file_sha256"]
    assert run(capsys, "amendment_act", "999", "approved", *base)[0] == 1
