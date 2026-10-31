"""The Learn module review sheet — ADR 0013 (A1, A8, A9, A10; addendum R7).

The sheet must be current, deterministic, one section per committed module,
keep the printed Articles apart from the linked ones, and carry a ledger
template in the exact form ``learn_ledger`` validates that cannot pass unfilled.
It records no decision. Writes go to temporary paths only; no database is used.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import scripts.learn_module_review_sheet as cli
from scripts.part_iii.learn_artifact import LearnArtifactError, read_learn_artifact
from scripts.part_iii.learn_ledger import (
    LearnLedgerEntry,
    LearnLedgerError,
    entry_problems,
    read_learn_ledger,
)
from scripts.part_iii.learn_review_sheet import review_sheet
from scripts.part_iii.source import LEARN_SHEET_PATH

ARTIFACT = read_learn_artifact()
NOW = datetime(2026, 10, 11, 12, 0, 0, tzinfo=UTC)


def _sections(sheet: str) -> list[str]:
    return re.split(r"^(?=## Module )", sheet, flags=re.MULTILINE)[1:]


def _templates(sheet: str) -> list[dict[str, Any]]:
    blocks = re.findall(r"```json\n(.*?)\n```", sheet, flags=re.DOTALL)
    return [json.loads(block) for block in blocks]


def _line(section: str, label: str) -> str:
    match = re.search(rf"^- {re.escape(label)}: (.*)$", section, flags=re.MULTILINE)
    assert match is not None, label
    return match.group(1)


# ------------------------------------------------------------------ the committed sheet


def test_the_committed_sheet_is_current() -> None:
    assert LEARN_SHEET_PATH.read_text(encoding="utf-8") == cli.render_sheet()


def test_generation_is_deterministic() -> None:
    first = review_sheet(read_learn_artifact())
    second = review_sheet(read_learn_artifact())

    assert first == second
    assert first.encode("utf-8") == LEARN_SHEET_PATH.read_bytes()


def test_one_section_per_module_in_printed_order() -> None:
    sections = _sections(cli.render_sheet())

    assert [s.splitlines()[0] for s in sections] == [
        f"## Module {module.order_index} — {module.title}" for module in ARTIFACT.modules
    ]
    assert sections[6].splitlines()[0] == "## Module 7 — [Saving of Certain Laws]"


def test_each_section_states_the_module_as_committed() -> None:
    for module, section in zip(ARTIFACT.modules, _sections(cli.render_sheet()), strict=True):
        assert _line(section, "Order") == f"{module.order_index} of 8, in printed order"
        assert _line(section, "Printed sub-heading") == f"`{module.title}`"
        assert (
            f"- PDF page {module.heading_pdf_page} (derived reference page "
            f"{module.heading_printed_page}; the PDF prints no page numbers)"
        ) in section
        assert _line(section, "Articles printed under it") == ", ".join(module.printed_articles)
        assert _line(section, "Articles linked (explains)") == ", ".join(module.article_numbers)
        assert _line(section, "Review SHA-256") == f"`{module.review_sha256}`"
        assert _line(section, "Topic") == "Fundamental Rights; objective and body: none"


def test_31d_and_32a_are_printed_but_never_linked() -> None:
    sections = _sections(cli.render_sheet())
    linked = {
        label: _line(s, "Articles linked (explains)")
        for label, s in zip("12345678", sections, strict=True)
    }
    not_linked = {
        label: _line(s, "Printed but not linked (omitted, A8)")
        for label, s in zip("12345678", sections, strict=True)
    }

    assert _line(sections[6], "Articles printed under it") == "31A, 31B, 31C, 31D"
    assert _line(sections[7], "Articles printed under it") == "32, 32A, 33, 34, 35"
    assert not_linked == {**dict.fromkeys("123456", "none"), "7": "31D", "8": "32A"}
    for numbers in linked.values():
        assert not {"31", "31D", "32A"} & set(numbers.split(", "))
    assert "Article 31 is printed under the omitted" in cli.render_sheet()


def test_the_checklist_is_unchecked_and_nothing_is_decided() -> None:
    sheet = cli.render_sheet()

    assert sheet.count("- [ ] ") == 4 * 8
    assert "[x]" not in sheet.lower()
    assert sheet.count('"decision": "<approved|rejected>"') == 8
    assert sheet.count('"reviewer_email": "<your app account email>"') == 8
    assert "@" not in sheet  # no account of any kind
    assert "verified" not in sheet.lower()


# ------------------------------------------------------------------ the ledger template


def test_each_template_is_the_exact_ledger_schema_for_its_module() -> None:
    templates = _templates(cli.render_sheet())

    assert len(templates) == 8
    for module, template in zip(ARTIFACT.modules, templates, strict=True):
        assert set(template) == set(LearnLedgerEntry.model_fields)
        assert set(template["checks"]) == {
            "title_matches_printed_heading",
            "order_matches_print",
            "articles_match_printed_list",
            "source_and_empty_text_confirmed",
        }
        assert template["order_index"] == module.order_index
        assert template["title"] == module.title
        assert template["review_sha256"] == module.review_sha256
        assert template["source_sha256"] == ARTIFACT.source_sha256
        assert set(template["checks"].values()) == {"<true|false>"}


def test_a_template_pasted_unchanged_is_refused(tmp_path: Path) -> None:
    for template in _templates(cli.render_sheet()):
        ledger = tmp_path / "learn_modules.jsonl"
        ledger.write_text(json.dumps(template) + "\n", encoding="utf-8")
        with pytest.raises(LearnLedgerError, match="module ledger line 1: invalid"):
            read_learn_ledger(ledger)


def test_a_template_filled_in_is_a_valid_decision() -> None:
    """The template's fixed fields bind the decision to its module: once the placeholders
    are filled (here with a synthetic reviewer), it passes every ledger check."""
    for template in _templates(cli.render_sheet()):
        filled = {
            **template,
            "checks": dict.fromkeys(template["checks"], True),
            "decision": "approved",
            "notes": "Synthetic fixture: compared with the printed page.",
            "reviewed_at": "2026-10-11T09:00:00Z",
            "reviewer_email": "reviewer@example.test",
        }
        assert entry_problems(LearnLedgerEntry.model_validate(filled), ARTIFACT, NOW) == []


# ------------------------------------------------------------------ the command


def test_the_command_writes_then_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sheet = tmp_path / "reviews" / "learn_modules_review_sheet.md"
    monkeypatch.setattr(cli, "SHEET_PATH", sheet)

    assert cli.main([]) == 0
    assert sheet.read_bytes() == cli.render_sheet().encode("utf-8")
    assert cli.main(["--check"]) == 0


def test_check_reports_a_missing_sheet_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet = tmp_path / "learn_modules_review_sheet.md"
    monkeypatch.setattr(cli, "SHEET_PATH", sheet)

    assert cli.main(["--check"]) == 1
    assert "MISSING" in capsys.readouterr().out
    assert not sheet.exists()


def test_check_reports_a_stale_sheet_and_leaves_it_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet = tmp_path / "learn_modules_review_sheet.md"
    stale = cli.render_sheet().replace("Module 7", "Module 9", 1).encode("utf-8")
    sheet.write_bytes(stale)
    monkeypatch.setattr(cli, "SHEET_PATH", sheet)

    assert cli.main(["--check"]) == 1
    assert "OUT OF DATE" in capsys.readouterr().out
    assert sheet.read_bytes() == stale


def test_an_unusable_artifact_is_refused_and_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet = tmp_path / "learn_modules_review_sheet.md"
    monkeypatch.setattr(cli, "SHEET_PATH", sheet)

    def refused() -> str:
        raise LearnArtifactError("synthetic failure")

    monkeypatch.setattr(cli, "render_sheet", refused)

    assert cli.main([]) == 1
    assert cli.main(["--check"]) == 1
    assert "Refused: synthetic failure" in capsys.readouterr().err
    assert not sheet.exists()
