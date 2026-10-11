"""Stage 12 checks on the loaded Learn modules (ADR 0013, A7–A10; addendum R1–R7).

After the module loader has run, the database must hold exactly what the
committed records hold, and every review state must be one the review ledger
explains. Read-only: nothing here writes.

- **The ledger** is valid against the committed records (``ledger_problems``):
  in particular no decision is stale, so every applied decision is bound to the
  current fingerprint of its module (A10).
- **The load** is complete and exact (``learn_load.plan_learn_load`` with no
  conflict and nothing left to insert): the approved source row, one module per
  slot 1–8 each identical to its committed record, and exactly the 27
  ``(learning_module, explains, article)`` relations — anything missing, extra,
  duplicated, reversed, of another type or endpoint, dangling or reaching
  another source is reported (A7, R5, R6).
- **Each module's review state** follows the Slice 5 rules, checked here on their
  own rather than shared with the apply step: its status is ``draft``,
  ``rejected`` or ``verified``; every ledger tag on its review rows is a decision
  of the ledger for that module; the applied decisions are a prefix of its
  decisions in ledger order; each applied decision's tag is on exactly its two
  rows (``submitted`` and its decision) by its reviewer's account, dated its
  ``reviewed_at``; and the stored status, reviewer and review time are what the
  last applied decision left — with none applied, ``draft`` and no reviewer or
  review time. A reviewer later made inactive does not invalidate an applied
  decision; a reviewer account that does not exist does.
- **R3**: a ``verified`` module links only Articles that are ``verified`` and
  not superseded.

Decisions in the ledger that are not yet applied are not problems: CI never
applies reviews, and a database may lag the ledger. Reports name modules by
order, Articles by number and lines by number, never content.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from scripts.part_iii.learn_artifact import LearnArtifact
from scripts.part_iii.learn_ledger import LearnLedgerEntry, ledger_problems
from scripts.part_iii.learn_load import plan_learn_load
from scripts.part_iii.learn_review import ModuleState, ReviewSnapshot, TaggedReview

ALLOWED_STATUSES = frozenset({"draft", "rejected", "verified"})
_LEFT = {"approved": ("approved", "verified"), "rejected": ("rejected", "rejected")}


def _structure_problems(snapshot: ReviewSnapshot, artifact: LearnArtifact) -> list[str]:
    load = plan_learn_load(snapshot.load, artifact)
    problems = [f"load: {conflict}" for conflict in load.conflicts]
    return problems + [f"module {order}: not loaded" for order in load.inserts]


def _applied_rows_problem(
    entry: LearnLedgerEntry, snapshot: ReviewSnapshot, rows: Sequence[TaggedReview]
) -> str | None:
    reviewer = snapshot.reviewers.get(entry.reviewer_email)
    if reviewer is None:
        return "its reviewer account does not exist"
    expected = sorted(["submitted", _LEFT[entry.decision][0]])
    if (
        sorted(str(row.action) for row in rows) != expected
        or any(row.reviewer_id != reviewer.id for row in rows)
        or any(row.created_at != entry.reviewed for row in rows)
    ):
        return "its tag is on review rows that are not this decision's two rows"
    return None


def _state_problem(
    order: int, state: ModuleState, applied: Sequence[LearnLedgerEntry], snapshot: ReviewSnapshot
) -> str | None:
    if not applied:
        expected: tuple[object, ...] = ("draft", None, None)
    else:
        last = applied[-1]
        reviewer = snapshot.reviewers.get(last.reviewer_email)
        expected = (
            _LEFT[last.decision][1],
            None if reviewer is None else reviewer.id,
            last.reviewed,
        )
    if (state.status, state.reviewer_id, state.reviewed_at) != expected:
        return (
            f"module {order}: its stored status, reviewer or review time is not what its "
            f"applied decisions leave (stored {state.status}, expected {expected[0]})"
        )
    return None


def _review_problems(
    order: int,
    state: ModuleState,
    lines: Sequence[tuple[int, LearnLedgerEntry]],
    snapshot: ReviewSnapshot,
) -> list[str]:
    """The module's review state against the ledger's decisions on it."""
    problems: list[str] = []
    if state.status not in ALLOWED_STATUSES:
        problems.append(f"module {order}: status {state.status} is not draft, rejected or verified")
    by_entry: dict[str, list[TaggedReview]] = {}
    for row in snapshot.tagged:
        if row.module_id == state.id:
            by_entry.setdefault(row.entry_id, []).append(row)
    if stray := sorted(set(by_entry) - {entry.entry_id for _, entry in lines}):
        problems.append(
            f"module {order}: review rows carry ledger tags the ledger does not hold {stray}"
        )
    flags = [entry.entry_id in by_entry for _, entry in lines]
    if any(later and not earlier for earlier, later in zip(flags, flags[1:], strict=False)):
        problems.append(f"module {order}: a later decision is applied before an earlier one")
    applied = [entry for (_, entry), done in zip(lines, flags, strict=True) if done]
    for (line, entry), done in zip(lines, flags, strict=True):
        if done and (problem := _applied_rows_problem(entry, snapshot, by_entry[entry.entry_id])):
            problems.append(f"line {line} (module {order}): {problem}")
    if (problem := _state_problem(order, state, applied, snapshot)) is not None:
        problems.append(problem)
    return problems


def _verified_link_problems(
    order: int, state: ModuleState, snapshot: ReviewSnapshot, artifact: LearnArtifact
) -> list[str]:
    """R3: a verified module links only verified, unsuperseded Articles."""
    if state.status != "verified":
        return []
    problems: list[str] = []
    for number in artifact.by_order()[order].article_numbers:
        article = snapshot.articles.get(number)
        if article is None or not article.verified or article.superseded:
            problems.append(
                f"module {order}: verified, but Article {number} is not verified and "
                "unsuperseded (R3)"
            )
    return problems


def learn_database_problems(
    snapshot: ReviewSnapshot,
    artifact: LearnArtifact,
    entries: Sequence[LearnLedgerEntry],
    now: datetime,
) -> list[str]:
    """Every problem with the stored modules, relations and review states (no writes)."""
    problems = [f"ledger: {problem}" for problem in ledger_problems(entries, artifact, now)]
    if snapshot.load.source is None:
        return [*problems, "the Part III source row is not loaded"]
    problems += _structure_problems(snapshot, artifact)
    by_module: dict[int, list[tuple[int, LearnLedgerEntry]]] = {}
    for line, entry in enumerate(entries, start=1):
        by_module.setdefault(entry.order_index, []).append((line, entry))
    for order, state in sorted(snapshot.modules.items()):
        if order not in artifact.by_order():
            continue  # a module outside slots 1–8: already a load problem
        problems += _review_problems(order, state, by_module.get(order, []), snapshot)
        problems += _verified_link_problems(order, state, snapshot, artifact)
    return problems
