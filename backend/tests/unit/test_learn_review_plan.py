"""Planning the Learn module review ledger, without a database — ADR 0013 (A9, A10;
addendum R2, R6, R7), REQ-CNT-002/006/009, REQ-REV-002/005.

The planner is pure: each test builds a snapshot of what a database would hold, with the
builders in ``learn_review_builders``; nothing connects anywhere. Reviewers and decisions
are synthetic (``*@example.test``), never the Content Reviewer's. Applying the plan and the
command are tested in ``test_learn_review_apply``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_load import LearnSnapshot
from scripts.part_iii.learn_review import (
    ArticleState,
    LearnReviewPlan,
    ModuleState,
    Reviewer,
    ReviewSnapshot,
    apply_learn_reviews,
)
from tests.unit.learn_load_builders import MODULE_IDS, full
from tests.unit.learn_review_builders import (
    ALL_CHECKED,
    EMAIL,
    NOW,
    REVIEWER,
    _has,
    _rows,
    _Session,
    draft,
    entry,
    left_by,
    plan,
    rejection,
    snapshot,
    tagged,
)

# ------------------------------------------------------------------- valid ledgers


def test_an_empty_ledger_is_a_no_op_whatever_is_stored() -> None:
    assert plan([], ReviewSnapshot(load=LearnSnapshot(source=None))) == LearnReviewPlan()


def test_one_approval_per_module_is_planned_in_ledger_order() -> None:
    result = plan([entry(order) for order in range(1, 9)])

    assert result.problems == []
    assert [(d.entry.order_index, d.applied) for d in result.decisions] == [
        (order, False) for order in range(1, 9)
    ]
    assert {d.reviewer_id for d in result.decisions} == {REVIEWER}


def test_a_rejection_then_a_later_approval_are_both_planned() -> None:
    result = plan([rejection(7), entry(7)])

    assert result.problems == []
    assert [d.entry.decision for d in result.pending] == ["rejected", "approved"]


def test_a_rejection_needs_no_verified_articles() -> None:
    drafts = {number: ArticleState(False, False) for number in EXPECTED_NUMBERS}

    assert plan([rejection(7)], snapshot(articles=drafts)).problems == []


# ------------------------------------------------------------------- the whole ledger first


@pytest.mark.parametrize(
    ("entries", "problem"),
    [
        ([entry(7, order_index=9)], "line 2 (module 9): no Learn module 9"),
        ([entry(7, review_sha256="0" * 64)], "line 2 (module 7): stale"),
        (
            [entry(7, checks=dict(ALL_CHECKED) | {"order_matches_print": False})],
            "an approval needs every check confirmed",
        ),
        ([entry(7), entry(7)], "line 3 (module 7): repeats the decision on line 2 (R7)"),
        (
            [entry(7), rejection(7, reviewed_at="2026-10-11T10:00:00Z")],
            "line 3 (module 7): a decision after the module's approval on line 2 (R7)",
        ),
        (
            [rejection(7, reviewed_at="2026-10-11T09:00:00Z"), entry(7)],
            "line 3 (module 7): the approval is not reviewed after the rejection on line 2 (R7)",
        ),
    ],
)
def test_ledger_problems_refuse_everything(entries: list[LearnLedgerEntry], problem: str) -> None:
    result = plan([entry(1), *entries])

    assert _has(result.problems, problem)
    assert result.decisions == []  # module 1's valid approval is refused too


# ------------------------------------------------------------------- the database state


def test_modules_not_loaded_as_committed_refuse_everything() -> None:
    load = full()
    missing = dataclasses.replace(load, modules=load.modules[1:])
    result = plan([entry(1)], snapshot(load=missing))
    assert _has(result.problems, "load: module 1 is not loaded")

    unlinked = dataclasses.replace(load, relations=load.relations[:-1])
    result = plan([entry(1)], snapshot(load=unlinked))
    assert _has(result.problems, "load: module 8: its relations are not the committed Articles")
    assert result.decisions == []

    result = plan([entry(1)], snapshot(load=LearnSnapshot(source=None)))
    assert _has(result.problems, "load: the Part III source row is not loaded")


@pytest.mark.parametrize(
    "reviewers",
    [{}, {EMAIL: Reviewer(REVIEWER, False)}],
    ids=["no account", "inactive account"],
)
def test_a_reviewer_without_an_active_account_refuses_everything(
    reviewers: dict[str, Reviewer],
) -> None:
    result = plan([entry(1), entry(7)], snapshot(reviewers=reviewers))

    assert _has(result.problems, "line 1 (module 1): the reviewer account does not exist")
    assert result.decisions == []


@pytest.mark.parametrize(
    ("state", "label"),
    [(ArticleState(False, False), "draft"), (ArticleState(True, True), "superseded")],
)
def test_an_approval_needs_every_linked_article_verified_and_unsuperseded(
    state: ArticleState, label: str
) -> None:
    articles = {number: ArticleState(True, False) for number in EXPECTED_NUMBERS}
    articles["31B"] = state

    result = plan([entry(7)], snapshot(articles=articles))

    assert result.problems == [
        "line 1 (module 7): Article 31B is not verified and unsuperseded (R2)"
    ], label


def test_an_omitted_article_never_matters_to_an_approval() -> None:
    articles = {number: ArticleState(True, False) for number in EXPECTED_NUMBERS}
    articles["31D"] = ArticleState(False, False)

    assert plan([entry(7)], snapshot(articles=articles)).problems == []


# ------------------------------------------------------------------- idempotency


def test_an_applied_approval_is_recognised_and_not_planned_again() -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(approval)}, tagged=tagged(approval))

    result = plan([approval], snap)

    assert result.problems == [] and result.pending == []
    assert [d.applied for d in result.decisions] == [True]


def test_an_applied_rejection_then_a_pending_approval() -> None:
    first, second = rejection(7), entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(first)}, tagged=tagged(first))

    result = plan([first, second], snap)

    assert result.problems == []
    assert [(d.entry.decision, d.applied) for d in result.decisions] == [
        ("rejected", True),
        ("approved", False),
    ]


@pytest.mark.parametrize(
    ("state", "label"),
    [
        (draft(7), "status left draft"),
        (ModuleState(MODULE_IDS[7], "rejected", REVIEWER, entry(7).reviewed), "status"),
        (ModuleState(MODULE_IDS[7], "verified", uuid.UUID(int=501), entry(7).reviewed), "reviewer"),
        (
            ModuleState(
                MODULE_IDS[7], "verified", REVIEWER, datetime(2026, 10, 11, 9, 0, 1, tzinfo=UTC)
            ),
            "review time",
        ),
    ],
)
def test_a_tag_whose_stored_state_disagrees_refuses_everything(
    state: ModuleState, label: str
) -> None:
    """Item 9: a tag alone is never enough; the module must hold what the decision left."""
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: state}, tagged=tagged(approval))

    result = plan([entry(1), approval], snap)

    assert _has(result.problems, "module 7: its stored status, reviewer or review time"), label
    assert result.decisions == []


@pytest.mark.parametrize(
    "rows",
    [
        lambda item: tagged(item)[:1],
        lambda item: (*tagged(item), tagged(item)[1]),
        lambda item: tagged(item, reviewer_id=uuid.UUID(int=501)),
        lambda item: tagged(item, created_at=datetime(2026, 10, 11, 9, 0, 1, tzinfo=UTC)),
        lambda item: tuple(dataclasses.replace(r, action="rejected") for r in tagged(item)),
    ],
    ids=["one row", "three rows", "another reviewer", "another time", "another action"],
)
def test_a_tag_on_rows_that_are_not_the_decisions_refuses_everything(rows: Any) -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(approval)}, tagged=rows(approval))

    result = plan([approval], snap)

    assert _has(
        result.problems, "line 1 (module 7): its tag is on review rows that are not this decision's"
    )


def test_a_tag_on_another_module_does_not_count_as_applied() -> None:
    approval = entry(7)
    elsewhere = tuple(dataclasses.replace(r, module_id=MODULE_IDS[6]) for r in tagged(approval))

    result = plan([approval], snapshot(tagged=elsewhere))

    assert _has(result.problems, "module 6: review rows carry ledger tags the ledger does not hold")
    assert result.decisions == []


def test_a_tag_the_ledger_does_not_hold_refuses_everything() -> None:
    gone = entry(7, notes="A decision since removed from the ledger.")
    snap = snapshot(modules={**snapshot().modules, 7: left_by(gone)}, tagged=tagged(gone))

    result = plan([entry(7)], snap)

    assert _has(result.problems, "module 7: review rows carry ledger tags the ledger does not hold")


def test_a_reviewed_state_no_tag_explains_refuses_everything() -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(approval)})

    result = plan([approval], snap)

    assert _has(result.problems, "stored verified, expected draft")


def test_a_module_reviewed_outside_the_ledger_refuses_everything() -> None:
    """Every loaded module is checked, not only those the ledger names."""
    outsider = ModuleState(MODULE_IDS[3], "verified", REVIEWER, NOW)

    result = plan([entry(7)], snapshot(modules={**snapshot().modules, 3: outsider}))

    assert result.problems == [
        "module 3: its stored status, reviewer or review time is not what its applied "
        "decisions leave (stored verified, expected draft)"
    ]
    assert result.decisions == []


def test_a_later_decision_applied_before_an_earlier_one_refuses_everything() -> None:
    first, second = rejection(7), entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(second)}, tagged=tagged(second))

    result = plan([first, second], snap)

    assert _has(result.problems, "module 7: a later decision is applied before an earlier one")


# ------------------------------------------------------------------- inactive reviewers

INACTIVE = {EMAIL: Reviewer(REVIEWER, False)}


def test_an_applied_decision_by_a_now_inactive_reviewer_stays_a_no_op() -> None:
    """A reviewer later made inactive does not undo a valid, fully matching review."""
    approval = entry(7)
    snap = snapshot(
        modules={**snapshot().modules, 7: left_by(approval)},
        tagged=tagged(approval),
        reviewers=INACTIVE,
    )

    result = plan([approval], snap)

    assert result.problems == []
    assert [(d.applied, d.reviewer_id) for d in result.decisions] == [(True, REVIEWER)]
    assert result.pending == []
    session = _Session(_rows())
    assert asyncio.run(apply_learn_reviews(session, result)) == 0  # type: ignore[arg-type]
    assert session.added == []


def test_a_pending_decision_by_an_inactive_reviewer_is_refused() -> None:
    result = plan([entry(7)], snapshot(reviewers=INACTIVE))

    assert result.problems == [
        "line 1 (module 7): the reviewer account does not exist or is not active"
    ]
    assert result.decisions == []


def test_an_applied_and_a_pending_decision_by_the_same_inactive_reviewer_refuse_the_batch() -> None:
    first, second = rejection(7), entry(7)
    snap = snapshot(
        modules={**snapshot().modules, 7: left_by(first)},
        tagged=tagged(first),
        reviewers=INACTIVE,
    )

    result = plan([first, second], snap)

    assert result.problems == [
        "line 2 (module 7): the reviewer account does not exist or is not active"
    ]  # the applied rejection itself raises nothing; the pending approval refuses all
    assert result.decisions == [] and result.pending == []


@pytest.mark.parametrize(
    ("rows", "state", "problem"),
    [
        (
            lambda item: tagged(item, reviewer_id=uuid.UUID(int=501)),
            lambda item: left_by(item),
            "line 1 (module 7): its tag is on review rows that are not this decision's two rows",
        ),
        (
            lambda item: tagged(item),
            lambda item: dataclasses.replace(left_by(item), reviewer_id=uuid.UUID(int=501)),
            "module 7: its stored status, reviewer or review time is not what its applied",
        ),
        (
            lambda item: tagged(item),
            lambda item: dataclasses.replace(
                left_by(item), reviewed_at=datetime(2026, 10, 11, 9, 0, 1, tzinfo=UTC)
            ),
            "module 7: its stored status, reviewer or review time is not what its applied",
        ),
        (
            lambda item: tagged(item),
            lambda item: draft(item.order_index),
            "module 7: its stored status, reviewer or review time is not what its applied",
        ),
    ],
    ids=[
        "rows by another account",
        "state names another reviewer",
        "state at another time",
        "state still draft",
    ],
)
def test_an_inactive_reviewer_does_not_excuse_a_mismatch(
    rows: Any, state: Any, problem: str
) -> None:
    approval = entry(7)
    snap = snapshot(
        modules={**snapshot().modules, 7: state(approval)},
        tagged=rows(approval),
        reviewers=INACTIVE,
    )

    result = plan([approval], snap)

    assert _has(result.problems, problem)
    assert result.decisions == []


def test_an_applied_decision_whose_reviewer_account_is_gone_is_a_conflict() -> None:
    approval = entry(7)
    snap = snapshot(
        modules={**snapshot().modules, 7: left_by(approval)}, tagged=tagged(approval), reviewers={}
    )

    result = plan([approval], snap)

    assert _has(result.problems, "line 1 (module 7): its reviewer account does not exist")
    assert result.decisions == []
