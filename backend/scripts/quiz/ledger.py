"""The quiz review ledger (REQ-QZ-004, REQ-REV-002–005, REQ-CNT-009; ADR 0014).

``backend/data/processed/reviews/quiz_questions.jsonl`` is written by the designated
Content Reviewer only; no tool writes or fills it. One decision per line, of two kinds:

- ``{"kind": "question", ...}`` — a decision on one candidate question, bound to its
  ``candidate_key`` and ``review_sha256`` (the exact record), the approved source's
  fingerprint, the reviewer's app ``reviewer_email`` and ``reviewed_at`` (UTC). The
  decision is ``approved``, ``rejected`` or ``changes_requested``, with ``notes`` either
  way and three ``checks``, all of which must be true for an approval.
- ``{"kind": "quiz", ...}`` — the decision to publish one quiz, bound to its
  ``quiz_key`` and ``membership_sha256`` (title, topic and every member's key and
  fingerprint, in order): ``approved`` (publish) or ``rejected`` (do not publish).

Sequence, per question or per quiz (as the Learn ledger's R7): one approval; or one
``rejected``/``changes_requested``, then at most one approval of the same fingerprint,
reviewed later. Nothing follows an approval, and a decision never repeats.

A decision on a fingerprint the candidate file no longer holds is **stale** and refuses
the whole ledger. Before it is applied, a decision can be withdrawn by deleting its line;
once applied, the record is in the database and is never overwritten (see ``load``).

Every line must be a decision; a problem names the line to fix. Nothing here reads or
writes a database.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator

from scripts.part_iii.ledger import Email, Hex64, Notes, Utc
from scripts.part_iii.source import EXPECTED_SHA256, PROCESSED_DIR
from scripts.quiz.candidates import CandidateSet, Key

LEDGER_PATH = PROCESSED_DIR / "reviews" / "quiz_questions.jsonl"


class QuizLedgerError(Exception):
    """The quiz ledger cannot be read; nothing is applied."""


class QuestionChecks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    one_correct_answer_matches_source: bool
    accurate_and_not_misleading: bool
    citation_correct: bool


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    reviewer_email: Email
    reviewed_at: Utc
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
    def reviewed(self) -> datetime:
        return datetime.strptime(self.reviewed_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)

    @property
    def tag(self) -> str:
        return f"[quiz-ledger:{self.entry_id}]"


class QuestionDecision(_Entry):
    kind: Literal["question"]
    candidate_key: Key
    review_sha256: Hex64
    source_sha256: Hex64
    decision: Literal["approved", "rejected", "changes_requested"]
    checks: QuestionChecks = Field(...)

    @property
    def subject(self) -> str:
        return f"question {self.candidate_key}"

    @property
    def bound_to(self) -> str:
        return self.review_sha256

    @property
    def all_checked(self) -> bool:
        c = self.checks
        return (
            c.one_correct_answer_matches_source
            and c.accurate_and_not_misleading
            and (c.citation_correct)
        )


class QuizDecision(_Entry):
    kind: Literal["quiz"]
    quiz_key: Key
    membership_sha256: Hex64
    decision: Literal["approved", "rejected"]

    @property
    def subject(self) -> str:
        return f"quiz {self.quiz_key}"

    @property
    def bound_to(self) -> str:
        return self.membership_sha256


Decision = Annotated[QuestionDecision | QuizDecision, Field(discriminator="kind")]
_ADAPTER: TypeAdapter[QuestionDecision | QuizDecision] = TypeAdapter(Decision)


def read_quiz_ledger(path: Path = LEDGER_PATH) -> list[QuestionDecision | QuizDecision]:
    """Every decision, in order (entry *n* is line *n*); an absent or empty ledger has none."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise QuizLedgerError("the quiz ledger cannot be read as UTF-8 text") from None
    entries: list[QuestionDecision | QuizDecision] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise QuizLedgerError(f"quiz ledger line {number}: blank; every line is a decision")
        try:
            entries.append(_ADAPTER.validate_json(line))
        except ValidationError as error:
            fields = sorted(
                {".".join(str(part) for part in item["loc"]) or "line" for item in error.errors()}
            )
            raise QuizLedgerError(f"quiz ledger line {number}: invalid {fields}") from None
    return entries


def entry_problems(
    entry: QuestionDecision | QuizDecision, candidates: CandidateSet, now: datetime
) -> list[str]:
    """Why one decision cannot stand against the candidate file; none if it can."""
    problems: list[str] = []
    if isinstance(entry, QuestionDecision):
        candidate = candidates.by_key().get(entry.candidate_key)
        if candidate is None:
            return [f"no candidate {entry.candidate_key} in the candidate file"]
        if entry.review_sha256 != candidate.review_sha256:
            problems.append("stale: the candidate has changed since this decision")
        if entry.source_sha256 != EXPECTED_SHA256:
            problems.append("the source fingerprint is not the approved PDF's")
        if entry.decision == "approved" and not entry.all_checked:
            problems.append("an approval needs every check confirmed")
    else:
        quiz = candidates.quiz(entry.quiz_key)
        if quiz is None:
            return [f"no quiz {entry.quiz_key} in the candidate file"]
        if entry.membership_sha256 != quiz.membership_sha256:
            problems.append("stale: the quiz's questions have changed since this decision")
    if entry.reviewed > now:
        problems.append("reviewed_at is in the future")
    return problems


def _sequence_problem(
    entry: QuestionDecision | QuizDecision,
    earlier: list[tuple[int, QuestionDecision | QuizDecision]],
) -> str | None:
    if not earlier:
        return None
    line, last = earlier[-1]
    if last.decision == "approved":
        return f"a decision after the approval on line {line}"
    if entry.decision != "approved":
        return f"a second non-approval; line {line} already decided against it"
    if entry.bound_to != last.bound_to:
        return f"the approval is not of the record decided on line {line}"
    if entry.reviewed <= last.reviewed:
        return f"the approval is not reviewed after line {line}"
    return None


def latest_approved_questions(
    entries: Sequence[QuestionDecision | QuizDecision],
) -> set[str]:
    """Candidate keys whose last decision in the ledger is an approval."""
    last: dict[str, str] = {}
    for entry in entries:
        if isinstance(entry, QuestionDecision):
            last[entry.candidate_key] = entry.decision
    return {key for key, decision in last.items() if decision == "approved"}


def ledger_problems(
    entries: Sequence[QuestionDecision | QuizDecision], candidates: CandidateSet, now: datetime
) -> list[str]:
    """Every problem in the ledger, by line, against the candidate file alone."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    history: dict[str, list[tuple[int, QuestionDecision | QuizDecision]]] = {}
    for line, entry in enumerate(entries, start=1):
        where = f"line {line} ({entry.subject})"
        problems += [f"{where}: {problem}" for problem in entry_problems(entry, candidates, now)]
        if entry.entry_id in seen:
            problems.append(f"{where}: repeats the decision on line {seen[entry.entry_id]}")
            continue
        seen[entry.entry_id] = line
        earlier = history.setdefault(entry.subject, [])
        if (problem := _sequence_problem(entry, earlier)) is not None:
            problems.append(f"{where}: {problem}")
        earlier.append((line, entry))
        if isinstance(entry, QuizDecision) and entry.decision == "approved":
            quiz = candidates.quiz(entry.quiz_key)
            approved = latest_approved_questions(entries[: line - 1])
            if quiz is not None and any(q.candidate_key not in approved for q in quiz.questions):
                problems.append(
                    f"{where}: publication needs every question of the quiz approved on an "
                    "earlier line"
                )
    return problems
