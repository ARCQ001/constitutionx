"""Delivering reviewed Learn lessons (ADR 0013; REQ-CNT-005/006/009). No migration.

A lesson is delivered into its module's existing ``objective`` and ``body`` columns, which the
module loader leaves empty. **Apply** acts on ledger decisions not yet applied, in ledger
order, each in the caller's transaction:

- every decision appends ``submitted`` and its action to ``content_review`` for the module,
  tagged ``[lesson-ledger:<id>]`` (a tag already present means applied);
- an approval also writes the lesson's objective and rendered body, but only into a module
  whose objective and body are both empty. A module already holding exactly that text is
  left alone; any other text is a **conflict** (a corrected lesson is a new decision for the
  owner, never an overwrite).

The module's own review fields (``verification_status``, ``reviewer_id``, ``reviewed_at``)
belong to its grouping decision and are never touched: a delivered lesson is served only
once the module is verified, and approving one never approves the other. An approval needs
the module present (order and title as the lesson names), every cited Article ``verified``
now, and the reviewer an existing active account. Any problem refuses every decision before
anything is written. Rows are only ever inserted or filled, never deleted.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview, LearningModule
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from scripts.learn_lesson.candidates import Lesson, LessonSet
from scripts.learn_lesson.ledger import TAG_PREFIX, LessonDecision, ledger_problems
from scripts.role_play.store import Source, read_source

__all__ = ["Source", "read_source"]

_ACTION = {
    "approved": ReviewAction.APPROVED,
    "rejected": ReviewAction.REJECTED,
    "changes_requested": ReviewAction.CHANGES_REQUESTED,
}


async def _module(
    session: AsyncSession, lesson: Lesson, source: Source, *, lock: bool = False
) -> LearningModule | None:
    statement = select(LearningModule).where(
        LearningModule.source_id == source.id,
        LearningModule.order_index == lesson.module_order_index,
    )
    if lock:
        statement = statement.with_for_update()
    return (await session.execute(statement)).scalar_one_or_none()


async def _tags(session: AsyncSession, module_id: uuid.UUID) -> set[str]:
    notes = (
        await session.execute(
            select(ContentReview.notes).where(
                ContentReview.content_type == ContentType.LEARNING_MODULE,
                ContentReview.content_id == module_id,
            )
        )
    ).scalars()
    return {n.split("]", 1)[0] + "]" for n in notes if n and n.startswith(TAG_PREFIX)}


@dataclass
class DeliveryPlan:
    apply: list[LessonDecision] = field(default_factory=list)
    applied: list[LessonDecision] = field(default_factory=list)
    deliver: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _delivery_problem(row: LearningModule, lesson: Lesson) -> str | None:
    """None when the module may take (or already holds) the lesson."""
    if row.objective is None and row.body is None:
        return None
    if (row.objective, row.body) == (lesson.objective, lesson.rendered_body()):
        return None
    return f"{lesson.lesson_key}: module holds other text (a correction needs an owner decision)"


def _approval_checks(
    plan: DeliveryPlan,
    entry: LessonDecision,
    lesson: Lesson,
    row: LearningModule,
    articles: dict[str, VerificationStatus],
) -> None:
    unverified = [n for n in lesson.articles() if articles.get(n) != VerificationStatus.VERIFIED]
    if unverified:
        plan.problems.append(f"{entry.lesson_key}: cited Articles not verified {unverified}")
    if problem := _delivery_problem(row, lesson):
        plan.problems.append(problem)
    elif row.body is None:
        plan.deliver.append(entry.lesson_key)
    if row.verification_status != VerificationStatus.VERIFIED:
        plan.notes.append(
            f"{entry.lesson_key}: module not verified yet; the lesson is served once its "
            "grouping decision is applied"
        )


async def plan_delivery(
    session: AsyncSession,
    lessons: LessonSet,
    entries: list[LessonDecision],
    source: Source,
    now: datetime | None = None,
) -> DeliveryPlan:
    plan = DeliveryPlan(problems=ledger_problems(entries, lessons, now or datetime.now(UTC)))
    if plan.problems:
        return plan
    by_key = lessons.by_key()
    articles = {
        a.number: a.verification_status
        for a in (
            await session.execute(select(Article).where(Article.source_id == source.id))
        ).scalars()
    }
    pending = False
    for entry in entries:
        lesson = by_key[entry.lesson_key].lesson
        row = await _module(session, lesson, source, lock=True)
        if row is None or row.title != lesson.module_title:
            plan.problems.append(f"{entry.lesson_key}: module {lesson.module_order_index} absent")
            continue
        if entry.tag in await _tags(session, row.id):
            if pending:
                plan.problems.append(f"{entry.lesson_key}: applied after an unapplied decision")
            plan.applied.append(entry)
            continue
        pending = True
        reviewer = (
            await session.execute(select(User).where(User.email == entry.reviewer_email))
        ).scalar_one_or_none()
        if reviewer is None or reviewer.status != UserStatus.ACTIVE:
            plan.problems.append(f"{entry.lesson_key}: reviewer is not an active account")
        if entry.decision == "approved":
            _approval_checks(plan, entry, lesson, row, articles)
        plan.apply.append(entry)
    return plan


async def apply_delivery(
    session: AsyncSession, lessons: LessonSet, source: Source, plan: DeliveryPlan
) -> int:
    if plan.problems:
        raise ValueError("a plan with problems is never applied")
    by_key = lessons.by_key()
    for entry in plan.apply:
        lesson = by_key[entry.lesson_key].lesson
        row = await _module(session, lesson, source, lock=True)
        assert row is not None
        reviewer_id = (
            await session.execute(select(User.id).where(User.email == entry.reviewer_email))
        ).scalar_one()
        if entry.decision == "approved" and row.body is None:
            row.objective = lesson.objective
            row.body = lesson.rendered_body()
        for step in (ReviewAction.SUBMITTED, _ACTION[entry.decision]):
            session.add(
                ContentReview(
                    content_type=ContentType.LEARNING_MODULE,
                    content_id=row.id,
                    reviewer_id=reviewer_id,
                    action=step,
                    notes=f"{entry.tag} {entry.notes}",
                )
            )
        await session.flush()
    return len(plan.apply)
