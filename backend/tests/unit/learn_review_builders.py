"""Ledger and snapshot builders shared by the Learn review and check unit tests.

Reviewers and decisions are synthetic (``*@example.test``), never the Content Reviewer's.
``_Session`` and ``_rows`` are the in-memory stand-ins the apply step writes to; nothing
here connects anywhere.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

from app.db.models.content import LearningModule
from app.db.models.enums import VerificationStatus
from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_artifact import read_learn_artifact
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_review import (
    ArticleState,
    LearnReviewPlan,
    ModuleState,
    Reviewer,
    ReviewSnapshot,
    TaggedReview,
    plan_learn_reviews,
)
from tests.unit.learn_load_builders import MODULE_IDS, full

LEARN = read_learn_artifact()
NOW = datetime(2026, 10, 11, 12, 0, 0, tzinfo=UTC)
EMAIL = "reviewer@example.test"
REVIEWER = uuid.UUID(int=500)
ALL_CHECKED = dict.fromkeys(
    (
        "title_matches_printed_heading",
        "order_matches_print",
        "articles_match_printed_list",
        "source_and_empty_text_confirmed",
    ),
    True,
)


def entry(order: int = 7, **overrides: Any) -> LearnLedgerEntry:
    module = LEARN.by_order()[order]
    fields = {
        "order_index": order,
        "title": module.title,
        "review_sha256": module.review_sha256,
        "source_sha256": LEARN.source_sha256,
        "reviewer_email": EMAIL,
        "reviewed_at": "2026-10-11T09:00:00Z",
        "decision": "approved",
        "notes": "Synthetic fixture: compared with the printed page.",
        "checks": dict(ALL_CHECKED),
    }
    return LearnLedgerEntry.model_validate(fields | overrides)


def rejection(order: int = 7, **overrides: Any) -> LearnLedgerEntry:
    fields = {
        "decision": "rejected",
        "reviewed_at": "2026-10-11T08:00:00Z",
        "checks": dict(ALL_CHECKED) | {"articles_match_printed_list": False},
    }
    return entry(order, **(fields | overrides))


def draft(order: int) -> ModuleState:
    return ModuleState(MODULE_IDS[order], "draft", None, None)


def snapshot(**changes: Any) -> ReviewSnapshot:
    """The eight modules loaded as drafts, every Part III Article verified, one reviewer."""
    base = ReviewSnapshot(
        load=full(),
        modules={order: draft(order) for order in range(1, 9)},
        articles={number: ArticleState(True, False) for number in EXPECTED_NUMBERS},
        reviewers={EMAIL: Reviewer(REVIEWER, True)},
    )
    return dataclasses.replace(base, **changes)


def tagged(item: LearnLedgerEntry, **changes: Any) -> tuple[TaggedReview, ...]:
    """The two review rows an applied decision leaves on its module."""
    action = "approved" if item.decision == "approved" else "rejected"
    rows = tuple(
        TaggedReview(MODULE_IDS[item.order_index], item.entry_id, act, REVIEWER, item.reviewed)
        for act in ("submitted", action)
    )
    return tuple(dataclasses.replace(row, **changes) for row in rows)


def left_by(item: LearnLedgerEntry) -> ModuleState:
    """The state an applied decision leaves its module in."""
    status = "verified" if item.decision == "approved" else "rejected"
    return ModuleState(MODULE_IDS[item.order_index], status, REVIEWER, item.reviewed)


def plan(entries: list[LearnLedgerEntry], snap: ReviewSnapshot | None = None) -> LearnReviewPlan:
    return plan_learn_reviews(snap or snapshot(), LEARN, entries, NOW)


def _has(problems: list[str], text: str) -> bool:
    return any(text in problem for problem in problems)


class _Session:
    def __init__(self, modules: dict[uuid.UUID, LearningModule]) -> None:
        self.modules = modules
        self.added: list[object] = []
        self.flushes = 0

    async def get_one(self, model: type[LearningModule], key: uuid.UUID) -> LearningModule:
        assert model is LearningModule
        return self.modules[key]

    def add_all(self, rows: Any) -> None:
        self.added.extend(rows)

    async def flush(self) -> None:
        self.flushes += 1


def _rows() -> dict[uuid.UUID, LearningModule]:
    rows = {}
    for module in LEARN.modules:
        row = LearningModule(
            title=module.title,
            topic=module.topic,
            order_index=module.order_index,
            objective=None,
            body=None,
            verification_status=VerificationStatus.DRAFT,
            reviewer_id=None,
            reviewed_at=None,
        )
        row.id = MODULE_IDS[module.order_index]
        rows[row.id] = row
    return rows
