"""The Article-by-Article report is current and shows no gaps — Learn (2026-10), ADR 0019."""

from __future__ import annotations

from scripts.constitution.report import REPORT_PATH, build


def test_the_committed_report_is_current() -> None:
    assert REPORT_PATH.read_text(encoding="utf-8") == build()


def test_every_substantive_article_has_a_current_draft_and_nothing_differs() -> None:
    report = build()
    assert "MISSING" not in report and "STALE draft" not in report
    assert "DIFFERS from the approved text" not in report
    assert "- review: reviewed: 30\n" in report  # the Part III ledger approvals only
    assert "- explanation: draft: 472\n" in report
