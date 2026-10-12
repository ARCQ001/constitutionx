"""Seed and content validation — CI stage 12 (§38; ADR 0010, P3-D12).

Checks the integrity rules §38 names, over whatever rows the database holds:

* **REQ-RULE-005** — every ``scenario_rule.citation`` is a well-formed §16.1
  Citation whose ``source_id`` resolves to a ``content_source`` row. Whether
  that source is *verified* cannot be checked: ``content_source`` has no
  verification status in §10 (ADR 0010, C6).
* **REQ-RP-001** — every ``decision_outcome.next_node_id`` is a node of the
  same ``role_play_scenario`` as the option it follows.
* **REQ-A11Y-004** — no ``visual_node.text_alternative`` is blank.
* **§11** — every stored JSONB value validates against its model (since spec v3.4
  that includes ``answer.given_answer`` → ``GivenAnswer`` and
  ``answer.correct_answer_snapshot`` → ``CorrectAnswer``), and a column with no §11
  contract, if one is ever added, holds no value at all.

JSONB is read raw, bypassing the validating column type, so an invalid row is
reported instead of aborting the run. A report names tables, row ids and the
rule broken — never the content itself.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError
from pydantic_core import to_json
from sqlalchemy import Column, func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.orm import aliased

from app.db.models import Base
from app.db.models.content import ContentSource
from app.db.models.role_play import DecisionNode, DecisionOption, DecisionOutcome
from app.db.models.scenario import ScenarioRule
from app.db.models.visual import VisualNode
from app.db.types import UnspecifiedJSONB, ValidatedJSONB
from app.schemas.jsonb.citation import Citation

RULE_CITATIONS = "REQ-RULE-005 scenario_rule citations"
NEXT_NODE_SCENARIO = "REQ-RP-001 decision_outcome.next_node_id in the same scenario"
TEXT_ALTERNATIVES = "REQ-A11Y-004 visual_node.text_alternative non-blank"
JSONB_CONTRACTS = "§11 JSONB values valid against their models"


@dataclass(frozen=True)
class Violation:
    check: str
    table: str
    row_id: uuid.UUID
    reason: str


@dataclass
class Report:
    rows_checked: dict[str, int] = field(default_factory=dict)
    violations: list[Violation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations


def _model_error(model: type[BaseModel], value: object) -> str | None:
    """Why ``value`` fails ``model`` — error types and locations only, never input."""
    try:
        model.model_validate_json(to_json(value))
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "(root)"
        return f"does not match {model.__name__}: {first['type']} at {location}"
    return None


async def _rule_citations(connection: AsyncConnection, report: Report) -> None:
    sources = set((await connection.execute(select(ContentSource.id))).scalars())
    rows = (
        await connection.execute(select(ScenarioRule.id, type_coerce(ScenarioRule.citation, JSONB)))
    ).all()
    report.rows_checked[RULE_CITATIONS] = len(rows)
    for row_id, citation in rows:
        reason = _model_error(Citation, citation)
        if reason is None and uuid.UUID(citation["source_id"]) not in sources:
            reason = "citation.source_id does not resolve to a content_source row"
        if reason:
            report.violations.append(Violation(RULE_CITATIONS, "scenario_rule", row_id, reason))


async def _next_node_scenario(connection: AsyncConnection, report: Report) -> None:
    option_node, target_node = aliased(DecisionNode), aliased(DecisionNode)
    linked = select(DecisionOutcome.id).where(DecisionOutcome.next_node_id.is_not(None))
    crossing = (
        select(DecisionOutcome.id)
        .join(DecisionOption, DecisionOutcome.option_id == DecisionOption.id)
        .join(option_node, DecisionOption.node_id == option_node.id)
        .join(target_node, DecisionOutcome.next_node_id == target_node.id)
        .where(option_node.scenario_id != target_node.scenario_id)
    )
    report.rows_checked[NEXT_NODE_SCENARIO] = len((await connection.execute(linked)).all())
    for row_id in (await connection.execute(crossing)).scalars():
        report.violations.append(
            Violation(
                NEXT_NODE_SCENARIO,
                "decision_outcome",
                row_id,
                "next_node_id belongs to a different role_play_scenario",
            )
        )


async def _text_alternatives(connection: AsyncConnection, report: Report) -> None:
    total = await connection.execute(select(func.count()).select_from(VisualNode))
    report.rows_checked[TEXT_ALTERNATIVES] = int(total.scalar_one())
    blank = select(VisualNode.id).where(VisualNode.text_alternative.regexp_match(r"^\s*$"))
    for row_id in (await connection.execute(blank)).scalars():
        report.violations.append(
            Violation(TEXT_ALTERNATIVES, "visual_node", row_id, "text_alternative is blank")
        )


def _jsonb_columns() -> list[Column[object]]:
    return [
        column
        for table in Base.metadata.sorted_tables
        for column in table.columns
        if isinstance(column.type, ValidatedJSONB | UnspecifiedJSONB)
    ]


async def _jsonb_contracts(connection: AsyncConnection, report: Report) -> None:
    checked = 0
    for column in _jsonb_columns():
        table = column.table
        query = select(table.c.id, type_coerce(column, JSONB)).where(column.is_not(None))
        column_type = column.type
        for row_id, value in (await connection.execute(query)).all():
            checked += 1
            reason: str | None = f"{column.name} has no §11 contract and must be NULL (C3)"
            if isinstance(column_type, ValidatedJSONB):
                reason = _model_error(column_type.model, value)
            if reason:
                report.violations.append(
                    Violation(JSONB_CONTRACTS, table.name, row_id, f"{column.name} {reason}")
                )
    report.rows_checked[JSONB_CONTRACTS] = checked


async def validate(connection: AsyncConnection) -> Report:
    """Run every stage 12 check against the database behind ``connection``."""
    report = Report()
    await _rule_citations(connection, report)
    await _next_node_scenario(connection, report)
    await _text_alternatives(connection, report)
    await _jsonb_contracts(connection, report)
    return report


def format_report(report: Report) -> str:
    lines = ["Seed and content validation (CI stage 12)"]
    for check, count in report.rows_checked.items():
        lines.append(f"  {check}: {count} rows checked")
    if report.ok:
        lines.append("OK: no violations")
    else:
        lines.append(f"FAILED: {len(report.violations)} violation(s)")
        for violation in report.violations:
            lines.append(
                f"  - [{violation.check}] {violation.table} {violation.row_id}: {violation.reason}"
            )
    return "\n".join(lines) + "\n"
