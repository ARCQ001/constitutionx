"""The Scenario Engine review ledger (ADR 0015 D1; REQ-REV-002–005, REQ-CNT-006/009).

``backend/data/processed/reviews/scenario.jsonl`` is written by the designated Content
Reviewer only; no tool writes or fills it. One decision per line, on one whole scenario
(its facts and questions, and every rule: condition, status, explanation, quotes and
citation), bound to the scenario's ``review_sha256`` and the approved source PDF's
fingerprint, with the reviewer's app ``reviewer_email``, ``reviewed_at`` (UTC) and
``notes``. The decision is ``approved``, ``rejected`` or ``changes_requested``; an approval
needs every check true, and the checks are the reviewer's own statement that they compared
each rule with the cited pages open.

Sequence per scenario (as the quiz ledger): one approval; or one ``rejected`` /
``changes_requested``, then at most one approval of the same fingerprint, reviewed later.
A decision on a fingerprint the candidate file no longer holds is stale and refuses the
whole ledger. Nothing here reads or writes a database.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from scripts.part_iii.ledger import Email, Hex64, Notes, Utc
from scripts.part_iii.source import EXPECTED_SHA256, PROCESSED_DIR
from scripts.scenario.candidates import CandidateSet

LEDGER_PATH = PROCESSED_DIR / "reviews" / "scenario.jsonl"
TAG_PREFIX = "[scenario-ledger:"


class ScenarioLedgerError(Exception):
    """The ledger cannot be read; nothing is applied."""


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    facts_neutral_and_complete: bool
    rules_match_cited_clauses: bool
    citations_and_pages_correct: bool
    nothing_reads_as_legal_advice: bool


class ScenarioDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    scenario_key: str
    review_sha256: Hex64
    source_sha256: Hex64
    reviewer_email: Email
    reviewed_at: Utc
    decision: Literal["approved", "rejected", "changes_requested"]
    checks: Checks
    notes: Notes

    @field_validator("reviewed_at")
    @classmethod
    def _a_real_time(cls, value: str) -> str:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return value

    @property
    def entry_id(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    @property
    def tag(self) -> str:
        return f"{TAG_PREFIX}{self.entry_id}]"

    @property
    def reviewed(self) -> datetime:
        return datetime.strptime(self.reviewed_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)

    @property
    def all_checked(self) -> bool:
        return all(self.checks.model_dump().values())


def read_ledger(path: Path = LEDGER_PATH) -> list[ScenarioDecision]:
    """Every decision, in order (entry *n* is line *n*); an absent ledger has none."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise ScenarioLedgerError("the ledger cannot be read as UTF-8 text") from None
    entries: list[ScenarioDecision] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise ScenarioLedgerError(f"ledger line {number}: blank; every line is a decision")
        try:
            entries.append(ScenarioDecision.model_validate_json(line))
        except ValidationError as error:
            fields = sorted({".".join(str(p) for p in e["loc"]) or "line" for e in error.errors()})
            raise ScenarioLedgerError(f"ledger line {number}: invalid {fields}") from None
    return entries


def _entry_problems(entry: ScenarioDecision, candidates: CandidateSet, now: datetime) -> list[str]:
    candidate = candidates.by_key().get(entry.scenario_key)
    if candidate is None:
        return [f"no scenario {entry.scenario_key} in the candidate file"]
    problems = []
    if entry.review_sha256 != candidate.review_sha256:
        problems.append("stale: the scenario or a cited Article has changed since this decision")
    if entry.source_sha256 != EXPECTED_SHA256:
        problems.append("the source fingerprint is not the approved PDF's")
    if entry.decision == "approved" and not entry.all_checked:
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def ledger_problems(
    entries: Sequence[ScenarioDecision], candidates: CandidateSet, now: datetime
) -> list[str]:
    """Every problem in the ledger, by line, against the candidate file alone."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    history: dict[str, list[tuple[int, ScenarioDecision]]] = {}
    for line, entry in enumerate(entries, start=1):
        where = f"line {line} ({entry.scenario_key})"
        problems += [f"{where}: {p}" for p in _entry_problems(entry, candidates, now)]
        if entry.entry_id in seen:
            problems.append(f"{where}: repeats the decision on line {seen[entry.entry_id]}")
            continue
        seen[entry.entry_id] = line
        earlier = history.setdefault(entry.scenario_key, [])
        if earlier:
            last_line, last = earlier[-1]
            if last.decision == "approved":
                problems.append(f"{where}: a decision after the approval on line {last_line}")
            elif entry.decision != "approved":
                problems.append(f"{where}: a second non-approval after line {last_line}")
            elif entry.review_sha256 != last.review_sha256:
                problems.append(f"{where}: approves another version than line {last_line}")
            elif entry.reviewed <= last.reviewed:
                problems.append(f"{where}: not reviewed after line {last_line}")
        earlier.append((line, entry))
    return problems
