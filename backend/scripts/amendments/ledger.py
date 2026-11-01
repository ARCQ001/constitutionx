"""The owner's decisions on the Constitution Amendment Acts — one JSON line per decision.

``backend/data/processed/reviews/amendment_acts.jsonl`` is written only by
``scripts/record_owner_decision.py`` from the owner's own words; no other tool writes it.

Each decision binds to one Act's exact extracted version: ``review_sha256`` is the SHA-256 of
the canonical JSON of everything the reader is shown (title, long title, enacted text,
statement of objects and reasons, assent and commencement as printed, each section's number,
heading, text, pages and provision links, and the notes on source defects), together with the
official file it was read from (``file_sha256``). An approval needs every check confirmed. A
later extraction that changes anything the reader sees changes the fingerprint; a decision
bound to the old one is stale and refuses the whole ledger, so it is never carried over to a
new version. The earlier Learn approval does not approve any Act. Nothing here reads or writes
a database.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from scripts.part_iii.ledger import Email, Hex64, Notes, Utc
from scripts.part_iii.source import PROCESSED_DIR

LEDGER_PATH = PROCESSED_DIR / "reviews" / "amendment_acts.jsonl"
EXTRACTION_PATH = PROCESSED_DIR / "amendment_acts.jsonl"
TAG_PREFIX = "[amendment-ledger:"


class AmendmentLedgerError(Exception):
    """The ledger or the extraction cannot be read; nothing is applied."""


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    text_matches_the_official_file: bool
    sections_and_headings_correct: bool
    provision_links_correct: bool
    source_defects_disclosed: bool


class ActDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    act_number: int = Field(ge=1, le=999)
    review_sha256: Hex64
    file_sha256: Hex64
    reviewer_email: Email
    reviewed_at: Utc
    decision: Literal["approved", "rejected"]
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


def review_fingerprint(record: Mapping[str, Any]) -> str:
    """The fingerprint of one extracted Act: everything the reader is shown, and its file."""
    shown = {
        "number": record["number"],
        "year": record.get("year"),
        "title": record.get("title"),
        "long_title": record.get("long_title"),
        "language": record.get("language"),
        "text_sha256": record.get("text_sha256"),
        "objects_and_reasons": record.get("objects_and_reasons"),
        "objects_note": record.get("objects_note"),
        "assent_as_printed": record.get("assent_as_printed"),
        "commencement": record.get("commencement"),
        "file_sha256": record.get("file_sha256"),
        "file_pages": record.get("file_pages"),
        "text_method": record.get("text_method"),
        "sections": [
            {
                "ordinal": s["ordinal"],
                "number": s["number"],
                "heading": s["heading"],
                "text_sha256": s["text_sha256"],
                "pages": [s["pdf_page_first"], s["pdf_page_last"]],
                "provisions": s["provisions"],
                "note": s.get("note"),
            }
            for s in record.get("sections", [])
        ],
    }
    canonical = json.dumps(shown, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_extraction(path: Path = EXTRACTION_PATH) -> dict[int, dict[str, Any]]:
    """The committed extraction, by Act number."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        raise AmendmentLedgerError("the extraction cannot be read as UTF-8 text") from None
    records = [json.loads(line) for line in lines if line.strip()]
    return {int(r["number"]): r for r in records}


def read_ledger(path: Path = LEDGER_PATH) -> list[ActDecision]:
    """Every decision, in order (entry *n* is line *n*); an absent ledger has none."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise AmendmentLedgerError("the ledger cannot be read as UTF-8 text") from None
    entries: list[ActDecision] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise AmendmentLedgerError(f"ledger line {number}: blank; every line is a decision")
        try:
            entries.append(ActDecision.model_validate_json(line))
        except ValidationError as error:
            fields = sorted({".".join(str(p) for p in e["loc"]) or "line" for e in error.errors()})
            raise AmendmentLedgerError(f"ledger line {number}: invalid {fields}") from None
    return entries


def _entry_problems(
    entry: ActDecision, records: Mapping[int, Mapping[str, Any]], now: datetime
) -> list[str]:
    record = records.get(entry.act_number)
    if record is None:
        return [f"no Act {entry.act_number} in the extraction"]
    problems = []
    if record.get("problems"):
        problems.append("the extraction reports problems for this Act")
    if entry.review_sha256 != review_fingerprint(record):
        problems.append("stale: the Act's extracted text or sections changed since this decision")
    if entry.file_sha256 != record.get("file_sha256"):
        problems.append("the file fingerprint is not the extraction's official file")
    if entry.decision == "approved" and not entry.all_checked:
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def ledger_problems(
    entries: Sequence[ActDecision], records: Mapping[int, Mapping[str, Any]], now: datetime
) -> list[str]:
    """Every problem in the ledger, by line, against the extraction alone."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    history: dict[int, list[tuple[int, ActDecision]]] = {}
    for line, entry in enumerate(entries, start=1):
        where = f"line {line} (Act {entry.act_number})"
        problems += [f"{where}: {p}" for p in _entry_problems(entry, records, now)]
        if entry.entry_id in seen:
            problems.append(f"{where}: repeats the decision on line {seen[entry.entry_id]}")
            continue
        seen[entry.entry_id] = line
        earlier = history.setdefault(entry.act_number, [])
        if earlier:
            last_line, last = earlier[-1]
            if last.decision == "approved":
                problems.append(f"{where}: a decision after the approval on line {last_line}")
            elif entry.decision != "approved":
                problems.append(f"{where}: a second rejection after line {last_line}")
            elif entry.reviewed <= last.reviewed:
                problems.append(f"{where}: not reviewed after line {last_line}")
        earlier.append((line, entry))
    return problems
