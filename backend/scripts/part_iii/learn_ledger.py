"""The Learn module review ledger (ADR 0013, A9, A10; addendum R7; REQ-REV-002–005).

``backend/data/processed/reviews/learn_modules.jsonl`` is committed, one decision
per line, written by the designated Content Reviewer (A9) after comparing a
module record with the printed page. A decision binds to everything it was made
on:

- ``order_index`` and ``title`` — which module, as printed;
- ``review_sha256`` — the module record's fingerprint (A10): its metadata and
  its ordered Article mapping. If the record changes, its fingerprint changes,
  and every decision made on the old record is stale and refused;
- ``source_sha256`` — the approved PDF's fingerprint (P1);
- ``reviewer_email`` — the reviewer's app account (resolved when applied);
- ``reviewed_at`` — when, in UTC (``YYYY-MM-DDTHH:MM:SSZ``);
- ``decision`` — ``approved`` or ``rejected``, with ``notes`` either way
  (REQ-REV-004), and the four ``checks`` of ADR 0013's verification, all of
  which must be true for an approval.

Decisions on one module follow R7: one approval; or one rejection, then at
most one approval of the same fingerprint, reviewed later. A repeated
decision, or any decision after an approval, is refused.

Every line must be a decision: a blank or malformed line is refused by its line
number, so a problem always names the line to fix. Nothing here reads or writes
a database; the checks need only the committed module records.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    ValidationError,
    field_validator,
)

from scripts.part_iii.learn_artifact import LearnArtifact
from scripts.part_iii.ledger import Email, Hex64, Notes, Utc
from scripts.part_iii.source import EXPECTED_SHA256

Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class LearnLedgerError(Exception):
    """The module ledger cannot be read; nothing is applied."""


class LearnChecks(BaseModel):
    """ADR 0013's verification of a module record, as the reviewer confirmed it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    title_matches_printed_heading: bool
    order_matches_print: bool
    articles_match_printed_list: bool
    source_and_empty_text_confirmed: bool


class LearnLedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    order_index: Annotated[StrictInt, Field(ge=1)]
    title: Title
    review_sha256: Hex64
    source_sha256: Hex64
    reviewer_email: Email
    reviewed_at: Utc
    decision: Literal["approved", "rejected"]
    notes: Notes
    checks: LearnChecks = Field(...)

    @field_validator("reviewed_at")
    @classmethod
    def _a_real_time(cls, value: str) -> str:
        """The pattern alone admits ``2026-13-40T99:99:99Z``; the time must exist."""
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")  # ValueError → ValidationError
        return value

    @property
    def entry_id(self) -> str:
        """A short fingerprint of the whole decision: how it is recognised once applied."""
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    @property
    def reviewed(self) -> datetime:
        return datetime.strptime(self.reviewed_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)

    @property
    def tag(self) -> str:
        """Carried in the review notes, so a decision is applied once only."""
        return f"[learn-ledger:{self.entry_id}]"

    @property
    def all_checked(self) -> bool:
        checks = self.checks
        return (
            checks.title_matches_printed_heading
            and checks.order_matches_print
            and checks.articles_match_printed_list
            and checks.source_and_empty_text_confirmed
        )


def read_learn_ledger(path: Path) -> list[LearnLedgerEntry]:
    """Every decision, in order (entry *n* is line *n*); an absent or empty ledger has none."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise LearnLedgerError("the module ledger cannot be read as UTF-8 text") from None
    entries: list[LearnLedgerEntry] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise LearnLedgerError(f"module ledger line {number}: blank; every line is a decision")
        try:
            entries.append(LearnLedgerEntry.model_validate_json(line))
        except ValidationError as error:
            fields = sorted(
                {".".join(str(part) for part in item["loc"]) or "line" for item in error.errors()}
            )
            raise LearnLedgerError(f"module ledger line {number}: invalid {fields}") from None
    return entries


def entry_problems(entry: LearnLedgerEntry, artifact: LearnArtifact, now: datetime) -> list[str]:
    """Why one decision cannot stand against the committed module records; none if it can."""
    module = artifact.by_order().get(entry.order_index)
    if module is None:
        return [f"no Learn module {entry.order_index} in the committed records"]
    problems: list[str] = []
    if entry.title != module.title:
        problems.append(f"the title is not module {module.order_index}'s printed sub-heading")
    if entry.review_sha256 != module.review_sha256:
        problems.append("stale: the module record has changed since this decision (A10)")
    if entry.source_sha256 != EXPECTED_SHA256 or artifact.source_sha256 != EXPECTED_SHA256:
        problems.append("the source fingerprint is not the approved PDF's")
    if entry.decision == "approved" and not entry.all_checked:
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def _sequence_problem(
    entry: LearnLedgerEntry, earlier: list[tuple[int, LearnLedgerEntry]]
) -> str | None:
    """R7, against the earlier decisions on the same module (line, entry)."""
    if not earlier:
        return None
    line, last = earlier[-1]
    if last.decision == "approved":
        return f"a decision after the module's approval on line {line} (R7)"
    if entry.decision == "rejected":
        return f"a repeated rejection; the module was rejected on line {line} (R7)"
    if entry.review_sha256 != last.review_sha256:
        return f"the approval is not of the record rejected on line {line} (R7)"
    if entry.reviewed <= last.reviewed:
        return f"the approval is not reviewed after the rejection on line {line} (R7)"
    return None


def ledger_problems(
    entries: Sequence[LearnLedgerEntry], artifact: LearnArtifact, now: datetime
) -> list[str]:
    """Every problem in the module ledger, by line, against the committed records alone."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    history: dict[int, list[tuple[int, LearnLedgerEntry]]] = {}
    for line, entry in enumerate(entries, start=1):
        where = f"line {line} (module {entry.order_index})"
        problems += [f"{where}: {problem}" for problem in entry_problems(entry, artifact, now)]
        if entry.entry_id in seen:
            problems.append(f"{where}: repeats the decision on line {seen[entry.entry_id]} (R7)")
            continue
        seen[entry.entry_id] = line
        earlier = history.setdefault(entry.order_index, [])
        if (problem := _sequence_problem(entry, earlier)) is not None:
            problems.append(f"{where}: {problem}")
        earlier.append((line, entry))
    return problems
