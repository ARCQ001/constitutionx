"""Applying the quiz review ledger and publishing (REQ-QZ-001/004, REQ-CNT-006/009,
REQ-REV-002–005; ADR 0014).

As the Learn ledger tool: ``read_review_snapshot`` reads (in a write run locking the source
row, then the candidate quizzes ``FOR UPDATE`` in id order — see ``load``), ``plan_quiz_reviews``
decides from the snapshot alone, and ``apply_quiz_reviews`` writes in the caller's
transaction, refusing a plan with any problem before writing anything.

The rules — one problem anywhere refuses every decision:

- the whole ledger first (``ledger.ledger_problems``: format, stale fingerprints, approvals
  without every check, sequence, a publication before all its questions are approved);
- every candidate loaded exactly as committed (``load.plan_quiz_load``: no conflict and
  nothing left to insert);
- a decision applied now needs its reviewer to be an existing, active account; one already
  applied needs the account to exist, to confirm its rows. Candidates are drafted by an
  agent and have no author account, so author ≠ reviewer holds (REQ-REV-002);
- approving a question needs its referenced Article ``verified`` and unsuperseded now;
- publishing a quiz needs every one of its questions ``verified`` once this run's question
  decisions are applied, and nothing else in the quiz. Loading never publishes, and a
  published quiz never gains a question (``load``), so no unapproved candidate is served.

Statuses: a question goes ``draft`` → ``verified`` (approved), ``rejected``, or ``in_review``
(changes requested), and from ``rejected``/``in_review`` to ``verified`` by a later approval
of the same record; a quiz goes ``draft`` → ``published`` (approved) and stays ``draft`` when
publication is rejected. Each applied decision appends two ``content_review`` rows,
``submitted`` and its action, carrying a ``[quiz-ledger:<id>]`` tag; applying a valid ledger
again writes nothing. Every write that changes a question's served status or a quiz's status
updates the quiz row in the same transaction (ADR 0014), under the lock already held.

A decision is **already applied** exactly when its tag is on its subject's two rows, by its
reviewer, dated ``reviewed_at``, the applied decisions are a prefix of the subject's
decisions, and the stored state is what the last of them left. A tag the ledger does not
hold, or a reviewed state no tag explains, is a problem, never a silent skip.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentReview
from app.db.models.enums import (
    ContentType,
    QuizStatus,
    ReviewAction,
    UserStatus,
    VerificationStatus,
)
from app.db.models.identity import User
from app.db.models.quiz import Question, Quiz
from scripts.part_iii.artifact import Artifact
from scripts.quiz.candidates import CandidateSet
from scripts.quiz.ledger import QuestionDecision, QuizDecision, ledger_problems
from scripts.quiz.load import (
    QuizSnapshot,
    plan_quiz_load,
    read_quiz_snapshot,
    stored_questions_by_key,
    touch_quiz,
)

TAG_PREFIX = "[quiz-ledger:"
_TAG = re.compile(r"\[quiz-ledger:([0-9a-f]{16})\]")
_QUESTION = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED.value),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED.value),
    "changes_requested": (ReviewAction.CHANGES_REQUESTED, VerificationStatus.IN_REVIEW.value),
}
_QUIZ = {
    "approved": (ReviewAction.APPROVED, QuizStatus.PUBLISHED.value),
    "rejected": (ReviewAction.REJECTED, QuizStatus.DRAFT.value),
}
Entry = QuestionDecision | QuizDecision


class QuizReviewError(Exception):
    """The quiz ledger cannot be applied; nothing is written."""


@dataclass(frozen=True, slots=True)
class Reviewer:
    id: uuid.UUID
    active: bool


@dataclass(frozen=True, slots=True)
class TaggedReview:
    content_type: str
    content_id: uuid.UUID
    entry_id: str
    action: str | None
    reviewer_id: uuid.UUID
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewSnapshot:
    load: QuizSnapshot
    reviewers: Mapping[str, Reviewer] = field(default_factory=dict)
    tagged: tuple[TaggedReview, ...] = ()


@dataclass(frozen=True, slots=True)
class PlannedDecision:
    entry: Entry
    line: int
    #: The question's or the quiz's id; ``quiz_id`` is the quiz to update either way.
    subject_id: uuid.UUID
    quiz_id: uuid.UUID
    reviewer_id: uuid.UUID
    applied: bool


@dataclass
class QuizReviewPlan:
    decisions: list[PlannedDecision] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def pending(self) -> list[PlannedDecision]:
        return [decision for decision in self.decisions if not decision.applied]

    def report(self) -> str:
        pending = self.pending
        publish = sum(
            1
            for d in pending
            if isinstance(d.entry, QuizDecision) and d.entry.decision == "approved"
        )
        lines = [
            f"decisions to apply: {len(pending)} (quizzes to publish: {publish})",
            f"already applied: {len(self.decisions) - len(pending)}",
            f"problems: {len(self.problems)}",
            *(f"  {problem}" for problem in self.problems),
        ]
        return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class _Subject:
    """One question or quiz the ledger may decide: its id, its quiz, its stored state."""

    name: str
    content_type: str
    id: uuid.UUID
    quiz_id: uuid.UUID
    state: tuple[str | None, uuid.UUID | None, object]


def _subjects(snapshot: ReviewSnapshot, candidates: CandidateSet) -> dict[str, _Subject]:
    subjects: dict[str, _Subject] = {}
    for key, (stored_quiz, question) in stored_questions_by_key(snapshot.load, candidates).items():
        subjects[f"question {key}"] = _Subject(
            f"question {key}",
            ContentType.QUESTION.value,
            question.id,
            stored_quiz.id,
            (question.status, question.reviewer_id, question.reviewed_at),
        )
    for quiz in candidates.quizzes():
        stored = snapshot.load.quizzes.get(quiz.title, ())
        if len(stored) == 1:
            subjects[f"quiz {quiz.key}"] = _Subject(
                f"quiz {quiz.key}",
                ContentType.QUIZ.value,
                stored[0].id,
                stored[0].id,
                (stored[0].status, None, None),
            )
    return subjects


def _expected(entry: Entry | None, reviewer: Reviewer | None, kind: str) -> tuple[object, ...]:
    if kind == ContentType.QUIZ.value:
        return (QuizStatus.DRAFT.value if entry is None else _QUIZ[entry.decision][1], None, None)
    if entry is None:
        return (VerificationStatus.DRAFT.value, None, None)
    return (_QUESTION[entry.decision][1], None if reviewer is None else reviewer.id, entry.reviewed)


def _rows_ok(entry: Entry, reviewer: Reviewer, rows: Sequence[TaggedReview]) -> bool:
    action = (_QUESTION if isinstance(entry, QuestionDecision) else _QUIZ)[entry.decision][0]
    return (
        sorted(str(row.action) for row in rows)
        == sorted([ReviewAction.SUBMITTED.value, action.value])
        and all(row.reviewer_id == reviewer.id for row in rows)
        and all(row.created_at == entry.reviewed for row in rows)
    )


def _line_problem(
    entry: Entry,
    done: bool,
    reviewer: Reviewer | None,
    by_entry: Mapping[str, Sequence[TaggedReview]],
) -> str | None:
    """Applied: its account exists and its two rows are right. Pending: an active reviewer."""
    if done:
        if reviewer is None:
            return "its reviewer account does not exist"
        if not _rows_ok(entry, reviewer, by_entry[entry.entry_id]):
            return "its tag is on rows that are not this decision's two"
        return None
    if reviewer is None or not reviewer.active:
        return "the reviewer account does not exist or is not active"
    return None


def _subject_problems(
    subject: _Subject,
    lines: Sequence[tuple[int, Entry]],
    snapshot: ReviewSnapshot,
) -> tuple[list[str], list[bool]]:
    problems: list[str] = []
    by_entry: dict[str, list[TaggedReview]] = {}
    for row in snapshot.tagged:
        if row.content_type == subject.content_type and row.content_id == subject.id:
            by_entry.setdefault(row.entry_id, []).append(row)
    if stray := sorted(set(by_entry) - {entry.entry_id for _, entry in lines}):
        problems.append(f"{subject.name}: review rows carry tags the ledger does not hold {stray}")
    flags = [entry.entry_id in by_entry for _, entry in lines]
    if any(later and not earlier for earlier, later in zip(flags, flags[1:], strict=False)):
        problems.append(f"{subject.name}: a later decision is applied before an earlier one")
    last_entry: Entry | None = None
    last_reviewer: Reviewer | None = None
    for (line, entry), done in zip(lines, flags, strict=True):
        reviewer = snapshot.reviewers.get(entry.reviewer_email)
        if (problem := _line_problem(entry, done, reviewer, by_entry)) is not None:
            problems.append(f"line {line} ({subject.name}): {problem}")
        if done:
            last_entry, last_reviewer = entry, reviewer
    expected = _expected(last_entry, last_reviewer, subject.content_type)
    if subject.state != expected:
        problems.append(
            f"{subject.name}: its stored state is not what its applied decisions leave "
            f"(stored {subject.state[0]}, expected {expected[0]})"
        )
    return problems, flags


def _final_question_status(
    lines: Sequence[tuple[int, Entry]], state: tuple[str | None, uuid.UUID | None, object]
) -> str | None:
    """The question's status once every decision in the ledger is applied."""
    return _QUESTION[lines[-1][1].decision][1] if lines else state[0]


def plan_quiz_reviews(
    snapshot: ReviewSnapshot,
    candidates: CandidateSet,
    entries: Sequence[Entry],
    now: datetime,
) -> QuizReviewPlan:
    """What applying the ledger would do, decided from the snapshot alone (no database)."""
    plan = QuizReviewPlan()
    if not entries:
        return plan
    plan.problems += ledger_problems(entries, candidates, now)
    load = plan_quiz_load(snapshot.load, candidates)
    plan.problems += [f"load: {conflict}" for conflict in load.conflicts]
    plan.problems += [
        f"load: {key} is not loaded" for keys in load.inserts.values() for key in keys
    ]
    subjects = _subjects(snapshot, candidates)
    by_subject: dict[str, list[tuple[int, Entry]]] = {}
    for line, entry in enumerate(entries, start=1):
        by_subject.setdefault(entry.subject, []).append((line, entry))
    for name in sorted(set(by_subject) - set(subjects)):
        if not any(p.startswith("load:") for p in plan.problems):
            plan.problems.append(f"{name}: not loaded")
    for name, subject in sorted(subjects.items()):
        lines = by_subject.get(name, [])
        problems, flags = _subject_problems(subject, lines, snapshot)
        plan.problems += problems
        for (line, entry), done in zip(lines, flags, strict=True):
            reviewer = snapshot.reviewers.get(entry.reviewer_email)
            if reviewer is not None:
                plan.decisions.append(
                    PlannedDecision(entry, line, subject.id, subject.quiz_id, reviewer.id, done)
                )
    plan.problems += _article_problems(plan, snapshot, candidates)
    plan.problems += _publication_problems(plan, subjects, by_subject, candidates)
    plan.decisions.sort(key=lambda decision: decision.line)
    if plan.problems:
        plan.decisions.clear()
    return plan


def _article_problems(
    plan: QuizReviewPlan, snapshot: ReviewSnapshot, candidates: CandidateSet
) -> list[str]:
    problems: list[str] = []
    by_key = candidates.by_key()
    for decision in plan.pending:
        entry = decision.entry
        if isinstance(entry, QuestionDecision) and entry.decision == "approved":
            number = by_key[entry.candidate_key].reference.article_number
            article = snapshot.load.articles.get(number)
            if article is None or not article.verified or article.superseded:
                problems.append(
                    f"line {decision.line} (question {entry.candidate_key}): Article {number} "
                    "is not verified and unsuperseded"
                )
    return problems


def _publication_problems(
    plan: QuizReviewPlan,
    subjects: Mapping[str, _Subject],
    by_subject: Mapping[str, list[tuple[int, Entry]]],
    candidates: CandidateSet,
) -> list[str]:
    problems: list[str] = []
    for decision in plan.pending:
        entry = decision.entry
        if not (isinstance(entry, QuizDecision) and entry.decision == "approved"):
            continue
        quiz = candidates.quiz(entry.quiz_key)
        for question in () if quiz is None else quiz.questions:
            name = f"question {question.candidate_key}"
            subject = subjects.get(name)
            final = (
                None
                if subject is None
                else _final_question_status(by_subject.get(name, []), subject.state)
            )
            if final != VerificationStatus.VERIFIED.value:
                problems.append(
                    f"line {decision.line} (quiz {entry.quiz_key}): {name} would not be "
                    "verified; nothing is published"
                )
    return problems


# ------------------------------------------------------------------ the database parts


async def read_review_snapshot(
    session: AsyncSession,
    part_iii: Artifact,
    candidates: CandidateSet,
    emails: Sequence[str],
    *,
    lock: bool,
) -> ReviewSnapshot:
    load = await read_quiz_snapshot(session, part_iii, candidates, lock=lock)
    reviewers: dict[str, Reviewer] = {}
    for email in sorted(set(emails)):
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is not None:
            reviewers[email] = Reviewer(user.id, user.status is UserStatus.ACTIVE)
    ids: list[uuid.UUID] = []
    for found in load.quizzes.values():
        for quiz in found:
            ids.append(quiz.id)
            ids += [question.id for question in quiz.questions]
    tagged: tuple[TaggedReview, ...] = ()
    if ids:
        rows = (
            await session.execute(
                select(ContentReview).where(
                    ContentReview.content_type.in_([ContentType.QUESTION, ContentType.QUIZ]),
                    ContentReview.content_id.in_(ids),
                    ContentReview.notes.contains(TAG_PREFIX, autoescape=True),
                )
            )
        ).scalars()
        tagged = tuple(
            TaggedReview(
                row.content_type.value,
                row.content_id,
                entry_id,
                None if row.action is None else row.action.value,
                row.reviewer_id,
                row.created_at,
            )
            for row in rows
            for entry_id in _TAG.findall(row.notes or "")
        )
    return ReviewSnapshot(load=load, reviewers=reviewers, tagged=tagged)


def _provenance(entry: Entry) -> str:
    bound = (
        f"review_sha256={entry.review_sha256} source_sha256={entry.source_sha256}"
        if isinstance(entry, QuestionDecision)
        else f"membership_sha256={entry.membership_sha256}"
    )
    return f"{entry.tag} {entry.subject} {bound} reviewed_at={entry.reviewed_at}"


async def apply_quiz_reviews(session: AsyncSession, plan: QuizReviewPlan) -> int:
    """Apply every pending decision in the caller's transaction; how many were applied.

    The source and every candidate quiz are already locked ``FOR UPDATE`` (in id order) by
    the write-run snapshot; questions are written only under their quiz's lock.
    """
    if plan.problems:
        raise QuizReviewError(plan.report())
    applied = 0
    touched: set[uuid.UUID] = set()
    for decision in plan.pending:  # ledger order: a quiz's questions precede its publication
        entry = decision.entry
        if isinstance(entry, QuestionDecision):
            action, status = _QUESTION[entry.decision]
            kind = ContentType.QUESTION
            question = await session.get_one(Question, decision.subject_id)
            question.verification_status = VerificationStatus(status)
            question.reviewer_id = decision.reviewer_id
            question.reviewed_at = entry.reviewed
        else:
            action, status = _QUIZ[entry.decision]
            kind = ContentType.QUIZ
            quiz = await session.get_one(Quiz, decision.subject_id)
            quiz.status = QuizStatus(status)
        common = {"content_type": kind, "content_id": decision.subject_id}
        session.add_all(
            [
                ContentReview(
                    **common,
                    reviewer_id=decision.reviewer_id,
                    action=ReviewAction.SUBMITTED,
                    notes=f"Submitted from the quiz review ledger {entry.tag}",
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
        touched.add(decision.quiz_id)
        await session.flush()
        applied += 1
    for quiz_id in sorted(touched):
        await touch_quiz(session, quiz_id)
    await session.flush()
    return applied
