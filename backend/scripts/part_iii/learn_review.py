"""Applying the Learn module review ledger (ADR 0013, A9, A10; addendum R2, R6, R7;
REQ-CNT-002/006/009, REQ-REV-002/005).

Three parts, so that every decision is testable without a database:

- ``read_review_snapshot`` (async, reads only) gathers the load snapshot of
  ``learn_load`` — which reads the approved source row first, ``FOR UPDATE`` in a
  write run (R6) — plus each module's review state, each Part III Article's
  verification, the reviewer accounts the ledger names, and every module review
  row carrying a ``[learn-ledger:<id>]`` tag;
- ``plan_learn_reviews`` (pure) checks the whole ledger and every
  database-dependent condition, and decides what is pending and what is
  already applied;
- ``apply_learn_reviews`` (async) writes the pending decisions in the caller's
  transaction, and refuses a plan with any problem before writing anything.

The rules — one problem anywhere refuses every decision:

- the whole ledger first (``learn_ledger.ledger_problems``: format, unknown
  modules, stale fingerprints, approvals without every check, R7);
- the modules and their relations must be loaded exactly as committed
  (``learn_load.plan_learn_load``: no conflict and nothing left to insert);
- a decision applied now needs its reviewer to be an existing, active account
  (REQ-CNT-009); one already applied needs the account to exist, active or not,
  to confirm its rows — a reviewer later made inactive does not undo a valid
  review. The records' author is never an account, so author ≠ reviewer holds
  (REQ-REV-002);
- approving a module needs every linked Article ``verified`` and unsuperseded
  when the decision is applied (R2); a rejection needs nothing of them.

A decision is **already applied** only when its tag is on review rows of *its*
module — exactly two, ``submitted`` and its decision, by its reviewer, dated
``reviewed_at`` — and the applied decisions are a prefix of that module's
decisions in ledger order, and the module's stored state is what the last of
them left: its status, ``reviewer_id`` and ``reviewed_at`` (with none applied:
``draft``, no reviewer, no review time). A tag whose rows or state disagree, a
tag the ledger does not hold, or a reviewed state no tag explains, is a
problem: never a silent skip. Applying a decision appends the two review rows
(REQ-CNT-006) and sets only the module's status, reviewer and review time;
applying a valid ledger again writes nothing.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentReview, LearningModule
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.part_iii.artifact import Artifact
from scripts.part_iii.learn_artifact import LearnArtifact
from scripts.part_iii.learn_ledger import LearnLedgerEntry, ledger_problems
from scripts.part_iii.learn_load import LearnSnapshot, plan_learn_load, read_snapshot
from scripts.part_iii.load import stored_articles

TAG_PREFIX = "[learn-ledger:"
_TAG = re.compile(r"\[learn-ledger:([0-9a-f]{16})\]")
_DECIDED = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
}


class LearnReviewError(Exception):
    """The module ledger cannot be applied; nothing is written."""


@dataclass(frozen=True, slots=True)
class ModuleState:
    id: uuid.UUID
    status: str
    reviewer_id: uuid.UUID | None
    reviewed_at: datetime | None


@dataclass(frozen=True, slots=True)
class ArticleState:
    verified: bool
    superseded: bool


@dataclass(frozen=True, slots=True)
class Reviewer:
    id: uuid.UUID
    active: bool


@dataclass(frozen=True, slots=True)
class TaggedReview:
    """A review row of a module carrying one ledger tag (its id, as in ``entry_id``)."""

    module_id: uuid.UUID
    entry_id: str
    action: str | None
    reviewer_id: uuid.UUID
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewSnapshot:
    load: LearnSnapshot
    #: Slot → the module in it (only slots holding exactly one row).
    modules: Mapping[int, ModuleState] = field(default_factory=dict)
    #: Article number → its verification, for the approved source.
    articles: Mapping[str, ArticleState] = field(default_factory=dict)
    #: Ledger email → its account; an absent email has none.
    reviewers: Mapping[str, Reviewer] = field(default_factory=dict)
    tagged: tuple[TaggedReview, ...] = ()


@dataclass(frozen=True, slots=True)
class LearnDecision:
    entry: LearnLedgerEntry
    line: int
    module_id: uuid.UUID
    reviewer_id: uuid.UUID
    applied: bool


@dataclass
class LearnReviewPlan:
    decisions: list[LearnDecision] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def pending(self) -> list[LearnDecision]:
        return [decision for decision in self.decisions if not decision.applied]

    def report(self) -> str:
        lines = [
            f"decisions to apply: {len(self.pending)}",
            f"already applied: {len(self.decisions) - len(self.pending)}",
            f"problems: {len(self.problems)}",
            *(f"  {problem}" for problem in self.problems),
        ]
        return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- the plan


def _structure_problems(snapshot: ReviewSnapshot, artifact: LearnArtifact) -> list[str]:
    load = plan_learn_load(snapshot.load, artifact)
    problems = [f"load: {conflict}" for conflict in load.conflicts]
    problems += [f"load: module {order} is not loaded" for order in load.inserts]
    return problems


def _reviewer_problem(entry: LearnLedgerEntry, snapshot: ReviewSnapshot) -> str | None:
    reviewer = snapshot.reviewers.get(entry.reviewer_email)
    if reviewer is None or not reviewer.active:
        return "the reviewer account does not exist or is not active"
    return None


def _article_problems(
    entry: LearnLedgerEntry, artifact: LearnArtifact, snapshot: ReviewSnapshot
) -> list[str]:
    """R2: an approval needs every linked Article verified and unsuperseded now."""
    problems: list[str] = []
    for number in artifact.by_order()[entry.order_index].article_numbers:
        state = snapshot.articles.get(number)
        if state is None or not state.verified or state.superseded:
            problems.append(f"Article {number} is not verified and unsuperseded (R2)")
    return problems


def _rows_problem(
    entry: LearnLedgerEntry, reviewer: Reviewer | None, rows: Sequence[TaggedReview]
) -> str | None:
    """An applied decision's tag is on exactly its two rows, by its reviewer, at its time."""
    expected_action = _DECIDED[entry.decision][0].value
    actions = sorted(str(row.action) for row in rows)
    if (
        actions != sorted([ReviewAction.SUBMITTED.value, expected_action])
        or reviewer is None
        or any(row.reviewer_id != reviewer.id for row in rows)
        or any(row.created_at != entry.reviewed for row in rows)
    ):
        return "its tag is on review rows that are not this decision's two rows"
    return None


def _decision_problems(
    entry: LearnLedgerEntry,
    applied: bool,
    rows: Sequence[TaggedReview],
    snapshot: ReviewSnapshot,
    artifact: LearnArtifact,
) -> list[str]:
    """One decision. Applied: its account must exist to confirm its rows, active or not.
    Pending (applied now): its reviewer must be an existing, active account, and an
    approval needs every linked Article verified and unsuperseded (R2)."""
    reviewer = snapshot.reviewers.get(entry.reviewer_email)
    if applied:
        if reviewer is None:
            return ["its reviewer account does not exist"]
        problem = _rows_problem(entry, reviewer, rows)
        return [] if problem is None else [problem]
    problems = [] if (found := _reviewer_problem(entry, snapshot)) is None else [found]
    if entry.decision == "approved":
        problems += _article_problems(entry, artifact, snapshot)
    return problems


def _expected_state(
    applied: Sequence[tuple[LearnLedgerEntry, Reviewer | None]],
) -> tuple[str, uuid.UUID | None, datetime | None]:
    if not applied:
        return VerificationStatus.DRAFT.value, None, None
    entry, reviewer = applied[-1]
    status = _DECIDED[entry.decision][1].value
    return status, None if reviewer is None else reviewer.id, entry.reviewed


def _module_problems(
    order: int,
    lines: Sequence[tuple[int, LearnLedgerEntry]],
    state: ModuleState,
    snapshot: ReviewSnapshot,
    artifact: LearnArtifact,
) -> tuple[list[str], list[bool]]:
    """Everything about one module's decisions; returns its problems and each one's applied flag."""
    problems: list[str] = []
    tagged = [row for row in snapshot.tagged if row.module_id == state.id]
    by_entry: dict[str, list[TaggedReview]] = {}
    for row in tagged:
        by_entry.setdefault(row.entry_id, []).append(row)
    known = {entry.entry_id for _, entry in lines}
    if stray := sorted(set(by_entry) - known):
        problems.append(
            f"module {order}: review rows carry ledger tags the ledger does not hold {stray}"
        )
    flags = [entry.entry_id in by_entry for _, entry in lines]
    if any(later and not earlier for earlier, later in zip(flags, flags[1:], strict=False)):
        problems.append(f"module {order}: a later decision is applied before an earlier one")
    applied: list[tuple[LearnLedgerEntry, Reviewer | None]] = []
    for (line, entry), done in zip(lines, flags, strict=True):
        rows = by_entry.get(entry.entry_id, [])
        found = _decision_problems(entry, done, rows, snapshot, artifact)
        problems += [f"line {line} (module {order}): {problem}" for problem in found]
        if done:
            applied.append((entry, snapshot.reviewers.get(entry.reviewer_email)))
    expected = _expected_state(applied)
    if (state.status, state.reviewer_id, state.reviewed_at) != expected:
        problems.append(
            f"module {order}: its stored status, reviewer or review time is not what its "
            f"applied decisions leave (stored {state.status}, expected {expected[0]})"
        )
    return problems, flags


def plan_learn_reviews(
    snapshot: ReviewSnapshot,
    artifact: LearnArtifact,
    entries: Sequence[LearnLedgerEntry],
    now: datetime,
) -> LearnReviewPlan:
    """What applying the ledger would do, decided from the snapshot alone (no database)."""
    plan = LearnReviewPlan()
    if not entries:
        return plan
    plan.problems += ledger_problems(entries, artifact, now)
    plan.problems += _structure_problems(snapshot, artifact)
    by_module: dict[int, list[tuple[int, LearnLedgerEntry]]] = {}
    for line, entry in enumerate(entries, start=1):
        by_module.setdefault(entry.order_index, []).append((line, entry))
    # Every loaded module, not only those the ledger names: a module with no decision must
    # carry no ledger tag and still be a draft. A decision on a module that is not loaded
    # is already a ledger or load problem.
    for order, state in sorted(snapshot.modules.items()):
        lines = by_module.get(order, [])
        problems, flags = _module_problems(order, lines, state, snapshot, artifact)
        plan.problems += problems
        for (line, entry), done in zip(lines, flags, strict=True):
            reviewer = snapshot.reviewers.get(entry.reviewer_email)
            if reviewer is not None:
                plan.decisions.append(LearnDecision(entry, line, state.id, reviewer.id, done))
    plan.decisions.sort(key=lambda decision: decision.line)
    if plan.problems:
        plan.decisions.clear()
    return plan


# ------------------------------------------------------------------ the database parts


async def read_review_snapshot(
    session: AsyncSession, part_iii: Artifact, emails: Sequence[str], *, lock: bool
) -> ReviewSnapshot:
    """Read everything the plan needs; with ``lock``, the source row first, ``FOR UPDATE``."""
    load = await read_snapshot(session, part_iii, lock=lock)
    if load.source is None:
        return ReviewSnapshot(load=load)
    rows = (
        await session.execute(
            select(LearningModule).where(LearningModule.source_id == load.source.id)
        )
    ).scalars()
    by_slot: dict[int, list[LearningModule]] = {}
    for row in rows:
        if row.order_index is not None:
            by_slot.setdefault(row.order_index, []).append(row)
    modules = {
        slot: ModuleState(
            found[0].id,
            found[0].verification_status.value,
            found[0].reviewer_id,
            found[0].reviewed_at,
        )
        for slot, found in by_slot.items()
        if len(found) == 1
    }
    articles = {
        number: ArticleState(
            row.verification_status is VerificationStatus.VERIFIED, row.superseded_by_id is not None
        )
        for number, row in (await stored_articles(session, load.source.id)).items()
    }
    reviewers: dict[str, Reviewer] = {}
    for email in sorted(set(emails)):
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is not None:
            reviewers[email] = Reviewer(user.id, user.status is UserStatus.ACTIVE)
    return ReviewSnapshot(
        load=load,
        modules=modules,
        articles=articles,
        reviewers=reviewers,
        tagged=await _tagged(session, [state.id for state in modules.values()]),
    )


async def _tagged(
    session: AsyncSession, module_ids: Sequence[uuid.UUID]
) -> tuple[TaggedReview, ...]:
    if not module_ids:
        return ()
    rows = (
        await session.execute(
            select(ContentReview).where(
                ContentReview.content_type == ContentType.LEARNING_MODULE,
                ContentReview.content_id.in_(module_ids),
                ContentReview.notes.contains(TAG_PREFIX, autoescape=True),
            )
        )
    ).scalars()
    return tuple(
        TaggedReview(
            row.content_id,
            entry_id,
            None if row.action is None else row.action.value,
            row.reviewer_id,
            row.created_at,
        )
        for row in rows
        for entry_id in _TAG.findall(row.notes or "")
    )


def _provenance(entry: LearnLedgerEntry) -> str:
    return (
        f"{entry.tag} review_sha256={entry.review_sha256} source_sha256={entry.source_sha256} "
        f"order_index={entry.order_index} reviewed_at={entry.reviewed_at}"
    )


async def apply_learn_reviews(session: AsyncSession, plan: LearnReviewPlan) -> int:
    """Apply every pending decision in the caller's transaction; how many were applied."""
    if plan.problems:
        raise LearnReviewError(plan.report())
    applied = 0
    for decision in plan.pending:
        entry = decision.entry
        action, status = _DECIDED[entry.decision]
        row = await session.get_one(LearningModule, decision.module_id)
        common = {"content_type": ContentType.LEARNING_MODULE, "content_id": row.id}
        session.add_all(
            [
                ContentReview(
                    **common,
                    reviewer_id=decision.reviewer_id,
                    action=ReviewAction.SUBMITTED,
                    notes=f"Submitted from the Learn module review ledger {entry.tag}",
                    created_at=entry.reviewed,
                ),
                ContentReview(
                    **common,
                    reviewer_id=decision.reviewer_id,
                    action=action,
                    notes=f"{entry.notes}\n{_provenance(entry)}",
                    created_at=entry.reviewed,
                ),
            ]
        )
        row.verification_status = status
        row.reviewer_id = decision.reviewer_id
        row.reviewed_at = entry.reviewed
        await session.flush()
        applied += 1
    return applied
