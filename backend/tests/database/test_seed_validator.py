"""CI stage 12 seed validator — REQ-RULE-005, REQ-RP-001, REQ-A11Y-004, §11
(REQ-JSN-001); ADR 0010 P3-D12, C3, C6.

Each check is proven with a valid and an invalid row. Invalid JSONB is written
raw (``type_coerce`` to plain JSONB), bypassing validation on write — exactly
the kind of row the validator exists to catch. Phase 3 ships no seed content,
so on the real CI database every check honestly reports 0 rows.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import insert, type_coerce, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.config import get_settings
from app.db.models.quiz import Answer, QuizAttempt
from app.db.models.role_play import DecisionOutcome
from app.db.models.scenario import ScenarioRule
from app.db.models.visual import VisualNode
from app.db.seed_validation import (
    JSONB_CONTRACTS,
    NEXT_NODE_SCENARIO,
    RULE_CITATIONS,
    TEXT_ALTERNATIVES,
    Report,
    Violation,
    format_report,
    validate,
)
from scripts.validate_seed import main
from tests.database import factories

SENSITIVE = "".join(["SENSITIVE", "-", "CONTENT"])


def _checks(report: Report) -> list[str]:
    return [violation.check for violation in report.violations]


def _raw(value: Any) -> Any:
    """Write a JSONB value without the model validation of the column type."""
    return type_coerce(value, JSONB)


async def test_an_empty_database_passes_with_zero_rows(db: AsyncConnection) -> None:
    report = await validate(db)

    assert report.ok
    assert report.rows_checked == {
        RULE_CITATIONS: 0,
        NEXT_NODE_SCENARIO: 0,
        TEXT_ALTERNATIVES: 0,
        JSONB_CONTRACTS: 0,
    }


async def test_valid_content_passes(session: AsyncSession, db: AsyncConnection) -> None:
    await factories.scenario_with_rule(session)
    await factories.role_play_tree(session)
    await factories.visual_graph(session)

    report = await validate(db)

    assert report.ok, format_report(report)
    assert report.rows_checked[RULE_CITATIONS] == 1
    assert report.rows_checked[NEXT_NODE_SCENARIO] == 1
    assert report.rows_checked[TEXT_ALTERNATIVES] == 2
    assert report.rows_checked[JSONB_CONTRACTS] > 0


async def test_a_rule_citing_an_unknown_source_fails(
    session: AsyncSession, db: AsyncConnection
) -> None:
    """REQ-RULE-005. "Verified" cannot be checked — §10 gives sources no status (C6)."""
    scenario, _ = await factories.scenario_with_rule(session)
    await factories.add(
        session,
        ScenarioRule(
            scenario_id=scenario.id,
            condition={"all": [], "any": []},
            citation=factories.citation(uuid.uuid4()),
        ),
    )

    report = await validate(db)

    assert _checks(report) == [RULE_CITATIONS]
    assert "does not resolve" in report.violations[0].reason


async def test_a_malformed_rule_citation_fails(session: AsyncSession, db: AsyncConnection) -> None:
    scenario, _ = await factories.scenario_with_rule(session)
    await session.execute(
        insert(ScenarioRule).values(
            scenario_id=scenario.id,
            condition=_raw({"all": [], "any": []}),
            citation=_raw({"document": SENSITIVE}),
        )
    )

    report = await validate(db)

    assert RULE_CITATIONS in _checks(report)
    assert SENSITIVE not in format_report(report)  # rules and ids only, never content


async def test_a_next_node_in_another_scenario_fails(
    session: AsyncSession, db: AsyncConnection
) -> None:
    """REQ-RP-001: next_node_id must stay inside the option's scenario."""
    first, second = await factories.role_play_tree(session), await factories.role_play_tree(session)
    await session.execute(
        update(DecisionOutcome)
        .where(DecisionOutcome.id == first.outcome.id)
        .values(next_node_id=second.end.id)
    )

    report = await validate(db)

    assert _checks(report) == [NEXT_NODE_SCENARIO]
    assert report.violations[0].row_id == first.outcome.id


async def test_a_blank_text_alternative_fails(session: AsyncSession, db: AsyncConnection) -> None:
    """REQ-A11Y-004: NOT NULL is in the schema; blank is caught here."""
    graph = await factories.visual_graph(session)
    await session.execute(
        update(VisualNode).where(VisualNode.id == graph.first.id).values(text_alternative=" \t\n")
    )

    report = await validate(db)

    assert _checks(report) == [TEXT_ALTERNATIVES]
    assert report.violations[0].row_id == graph.first.id


async def test_an_invalid_jsonb_value_fails(session: AsyncSession, db: AsyncConnection) -> None:
    graph = await factories.visual_graph(session)
    await session.execute(
        update(VisualNode)
        .where(VisualNode.id == graph.second.id)
        .values(position=_raw({"x": SENSITIVE, "y": 0, "layer": None}))
    )

    report = await validate(db)

    assert _checks(report) == [JSONB_CONTRACTS]
    assert "position does not match NodePosition" in report.violations[0].reason
    assert SENSITIVE not in format_report(report)


async def test_any_given_answer_value_fails(session: AsyncSession, db: AsyncConnection) -> None:
    """C3 / A4: a value in the contract-less column is a violation even if it got in."""
    user = await factories.user(session)
    quiz, question = await factories.quiz_with_question(session)
    attempt = await factories.add(
        session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k")
    )
    await session.execute(
        insert(Answer).values(
            attempt_id=attempt.id, question_id=question.id, given_answer=_raw({"any": "value"})
        )
    )

    report = await validate(db)

    assert _checks(report) == [JSONB_CONTRACTS]
    assert "given_answer has no §11 contract" in report.violations[0].reason


def test_the_report_lists_counts_and_violations() -> None:
    passing = Report(rows_checked={RULE_CITATIONS: 0})
    assert format_report(passing).splitlines()[-1] == "OK: no violations"

    failing = Report(rows_checked={TEXT_ALTERNATIVES: 1})
    row_id = uuid.uuid4()
    failing.violations.append(
        Violation(TEXT_ALTERNATIVES, "visual_node", row_id, "text_alternative is blank")
    )
    text = format_report(failing)
    assert "FAILED: 1 violation(s)" in text
    assert str(row_id) in text


async def test_the_ci_command_passes_on_the_migrated_database(
    migrated_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``scripts/validate_seed.py``'s entry point — what CI stage 12 runs — on the
    migrated database, which holds no committed seed rows in Phase 3."""
    for name, value in {
        "APP_ENV": "development",
        "LOG_LEVEL": "INFO",
        "API_BASE_PATH": "/api/v1",
        "DATABASE_URL": migrated_url,
        "DB_POOL_SIZE": "1",
        "DB_MAX_OVERFLOW": "0",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        exit_code = await main()
    finally:
        get_settings.cache_clear()

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "OK: no violations" in out
    assert out.count("0 rows checked") == 4
