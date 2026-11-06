"""The role profile review ledger ("Understand your role"; ADR 0018).

``backend/data/processed/reviews/role_profiles.jsonl`` holds the owner's decisions only, as
transcribed from the owner's own words; no tool fills a check in. One decision per line on one
whole profile, bound to its ``review_sha256`` and the approved PDF. The checks include who holds
each power: approving a Role Play scenario never approves its role's profile, and a scenario
whose role comes from a profile is applied only once that exact profile is approved.

Sequence per profile (as the quiz ledger): one approval; or one ``rejected`` /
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
from scripts.role_profile.candidates import ProfileSet

LEDGER_PATH = PROCESSED_DIR / "reviews" / "role_profiles.jsonl"
TAG_PREFIX = "[profile-ledger:"


class ProfileLedgerError(Exception):
    """The ledger cannot be read; nothing is applied."""


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    items_match_cited_clauses: bool
    power_holders_correct: bool
    required_authorities_and_procedures_correct: bool
    quotes_citations_and_pages_correct: bool
    nothing_reads_as_legal_advice: bool


class ProfileDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    role_key: str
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


def read_ledger(path: Path = LEDGER_PATH) -> list[ProfileDecision]:
    """Every decision, in order (entry *n* is line *n*); an absent ledger has none."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise ProfileLedgerError("the ledger cannot be read as UTF-8 text") from None
    entries: list[ProfileDecision] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise ProfileLedgerError(f"ledger line {number}: blank; every line is a decision")
        try:
            entries.append(ProfileDecision.model_validate_json(line))
        except ValidationError as error:
            fields = sorted({".".join(str(p) for p in e["loc"]) or "line" for e in error.errors()})
            raise ProfileLedgerError(f"ledger line {number}: invalid {fields}") from None
    return entries


def _entry_problems(entry: ProfileDecision, candidates: ProfileSet, now: datetime) -> list[str]:
    candidate = candidates.by_key().get(entry.role_key)
    if candidate is None:
        return [f"no profile {entry.role_key} in the candidate file"]
    problems = []
    if entry.review_sha256 != candidate.review_sha256:
        problems.append("stale: the profile or a cited Article has changed since this decision")
    if entry.source_sha256 != EXPECTED_SHA256:
        problems.append("the source fingerprint is not the approved PDF's")
    if entry.decision == "approved" and not entry.all_checked:
        problems.append("an approval needs every check confirmed")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def ledger_problems(
    entries: Sequence[ProfileDecision], candidates: ProfileSet, now: datetime
) -> list[str]:
    """Every problem in the ledger, by line, against the candidate file alone."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    history: dict[str, list[tuple[int, ProfileDecision]]] = {}
    for line, entry in enumerate(entries, start=1):
        where = f"line {line} ({entry.role_key})"
        problems += [f"{where}: {p}" for p in _entry_problems(entry, candidates, now)]
        if entry.entry_id in seen:
            problems.append(f"{where}: repeats the decision on line {seen[entry.entry_id]}")
            continue
        seen[entry.entry_id] = line
        earlier = history.setdefault(entry.role_key, [])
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


def approved(entries: Sequence[ProfileDecision], candidates: ProfileSet) -> dict[str, str]:
    """Role name -> the profile fingerprint whose latest decision is an approval."""
    by_key = candidates.by_key()
    latest: dict[str, ProfileDecision] = {}
    for entry in entries:
        latest[entry.role_key] = entry
    return {
        by_key[k].profile.name: e.review_sha256
        for k, e in latest.items()
        if e.decision == "approved" and k in by_key and e.review_sha256 == by_key[k].review_sha256
    }


def profile_problems(
    role_names: dict[str, str], entries: Sequence[ProfileDecision], profiles: ProfileSet
) -> list[str]:
    """For each Role Play scenario key -> role name about to be approved: a role built from a
    profile needs that exact profile approved (its current fingerprint)."""
    names = {c.profile.name for c in profiles.profiles}
    ok = approved(entries, profiles)
    return [
        f"{key}: its role {name!r} comes from a profile that is not approved at its current "
        "fingerprint; approve the profile first"
        for key, name in role_names.items()
        if name in names and name not in ok
    ]
