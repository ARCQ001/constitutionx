"""The Part III review ledger (ADR 0012, A5; OA1, OA16, OA17; purpose.md REQ-CNT-011).

``backend/data/processed/reviews/part_iii.jsonl`` is committed, one decision
per line, written by the Content Reviewer after comparing an Article with the
printed page. A decision binds to everything it was made on:

- ``article`` and ``text_sha256`` — the exact extracted text reviewed;
- ``source_sha256`` — the approved PDF's fingerprint;
- ``printed_pages`` — where the Article is printed;
- ``reviewer_email`` — the reviewer's app account (resolved when applied);
- ``reviewed_at`` — when, in UTC (``YYYY-MM-DDTHH:MM:SSZ``);
- ``decision`` — ``approved`` or ``rejected``, with ``notes`` either way
  (REQ-REV-003/004), and the three ``checks`` of REQ-REV-003 that apply to a
  verbatim text, all of which must be true for an approval.

If the text changes, its fingerprint changes, and every decision made on the
old text is stale and refused (OA17). Nothing here writes to a database; the
checks below need only the committed extraction.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from scripts.part_iii.artifact import Artifact
from scripts.part_iii.source import EXPECTED_SHA256

Hex64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Utc = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class LedgerError(Exception):
    """The ledger cannot be read; nothing is applied."""


class Checks(BaseModel):
    """REQ-REV-003, as it applies to verbatim constitutional text."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    matches_printed_text: bool
    number_and_title_correct: bool
    nothing_added_or_left_out: bool


class LedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    article: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,3}[A-Z]{0,2}$")]
    text_sha256: Hex64
    source_sha256: Hex64
    printed_pages: tuple[int, int]
    reviewer_email: Email
    reviewed_at: Utc
    decision: Literal["approved", "rejected"]
    notes: Notes
    checks: Checks = Field(...)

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
        return f"[ledger:{self.entry_id}]"


def read_ledger(path: Path) -> list[LedgerEntry]:
    """Every decision in the ledger, in order; an absent or empty ledger has none."""
    if not path.exists():
        return []
    entries: list[LedgerEntry] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entries.append(LedgerEntry.model_validate_json(line))
        except ValidationError as error:
            fields = sorted(
                {".".join(str(part) for part in item["loc"]) for item in error.errors()}
            )
            raise LedgerError(f"ledger line {number}: invalid {fields}") from None
    return entries


def entry_problems(entry: LedgerEntry, artifact: Artifact, now: datetime) -> list[str]:
    """Why a decision cannot be applied to the committed extraction; none if it can."""
    article = artifact.by_number().get(entry.article)
    if article is None:
        return ["no such Part III Article in the extraction"]
    problems: list[str] = []
    if entry.text_sha256 != article.text_sha256:
        problems.append("stale: the Article text has changed since this decision")
    if entry.source_sha256 != EXPECTED_SHA256 or artifact.source_sha256 != EXPECTED_SHA256:
        problems.append("the source fingerprint is not the approved PDF's")
    if entry.printed_pages != article.printed_pages:
        problems.append(f"printed pages are {list(article.printed_pages)}")
    checks = entry.checks
    all_checked = (
        checks.matches_printed_text
        and checks.number_and_title_correct
        and checks.nothing_added_or_left_out
    )
    if entry.decision == "approved" and not all_checked:
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def ledger_problems(entries: Sequence[LedgerEntry], artifact: Artifact, now: datetime) -> list[str]:
    """Every problem in the ledger against the extraction alone (no database)."""
    return [
        f"entry {index} (Article {entry.article}): {problem}"
        for index, entry in enumerate(entries, start=1)
        for problem in entry_problems(entry, artifact, now)
    ]
