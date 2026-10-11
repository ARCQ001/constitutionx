"""Validating the loaded Learn modules, without a database — ADR 0013 (A7–A10; addendum
R1–R7).

The checks are pure: each test builds a snapshot of what a database would hold, with the
builders the review tests use. The command runs against in-memory stand-ins; nothing
connects anywhere. Reviewers and decisions are synthetic (``*@example.test``).
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import scripts.validate_learn_modules as cli
from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_checks import learn_database_problems
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_load import LearnSnapshot
from scripts.part_iii.learn_review import ArticleState, ModuleState, Reviewer, ReviewSnapshot
from tests.unit.test_learn_load_plan import ARTICLE_IDS, MODULE_IDS, OTHER_SOURCE, full
from tests.unit.test_learn_review_plan import (
    EMAIL,
    LEARN,
    NOW,
    REVIEWER,
    draft,
    entry,
    left_by,
    rejection,
    snapshot,
    tagged,
)


def problems(entries: list[LearnLedgerEntry], snap: ReviewSnapshot | None = None) -> list[str]:
    return learn_database_problems(snap or snapshot(), LEARN, entries, NOW)


def applied(*items: LearnLedgerEntry, **changes: Any) -> ReviewSnapshot:
    """A snapshot in which ``items`` (one per module, in order) have been applied."""
    modules = dict(snapshot().modules)
    rows: tuple[Any, ...] = ()
    for item in items:
        modules[item.order_index] = left_by(item)
        rows += tagged(item)
    return snapshot(modules=modules, tagged=rows, **changes)


# ------------------------------------------------------------------- valid states


def test_a_fresh_load_with_no_ledger_is_valid() -> None:
    assert problems([]) == []


def test_a_fully_reviewed_database_is_valid() -> None:
    approvals = [entry(order) for order in range(1, 9)]

    assert problems(approvals, applied(*approvals)) == []


def test_decisions_not_yet_applied_are_not_problems() -> None:
    """CI never applies reviews; a database may lag the ledger."""
    assert problems([entry(order) for order in range(1, 9)]) == []
    first, second = rejection(7), entry(7)
    assert problems([first, second], applied(first)) == []


def test_a_draft_module_may_link_draft_articles() -> None:
    """R1: drafts link loaded, identical Articles whatever their state; R3 is for verified."""
    drafts = {number: ArticleState(False, False) for number in EXPECTED_NUMBERS}

    assert problems([], snapshot(articles=drafts)) == []


def test_an_applied_decision_by_a_now_inactive_reviewer_stays_valid() -> None:
    approval = entry(7)
    snap = applied(approval, reviewers={EMAIL: Reviewer(REVIEWER, False)})

    assert problems([approval], snap) == []


# ------------------------------------------------------------------- the ledger and the load


def test_a_stale_ledger_is_reported() -> None:
    assert problems([entry(7, review_sha256="0" * 64)]) == [
        "ledger: line 1 (module 7): stale: the module record has changed since this decision (A10)"
    ]


def test_a_missing_source_is_reported() -> None:
    assert problems([], snapshot(load=LearnSnapshot(source=None))) == [
        "the Part III source row is not loaded"
    ]


def _load(**changes: Any) -> ReviewSnapshot:
    return snapshot(load=dataclasses.replace(full(), **changes))


def test_a_module_or_relation_that_is_not_as_committed_is_reported() -> None:
    load = full()
    assert "module 1: not loaded" in problems([], _load(modules=load.modules[1:]))
    assert "load: module 8: its relations are not the committed Articles" in problems(
        [], _load(relations=load.relations[:-1])
    )
    reversed_edge = dataclasses.replace(
        load.relations[0], from_type="article", to_type="learning_module"
    )
    found = problems([], _load(relations=(reversed_edge, *load.relations[1:])))
    assert any("is not (learning_module, explains, article)" in p for p in found)


def test_a_relation_reaching_another_source_is_reported() -> None:
    load = full()
    foreign = uuid.UUID(int=55)
    reaching = dataclasses.replace(load.relations[0], id=uuid.UUID(int=56), to_id=foreign)
    snap = _load(
        relations=(*load.relations, reaching),
        article_sources={**load.article_sources, foreign: OTHER_SOURCE},
    )

    assert f"load: relation {reaching.id}: to an article of another source" in problems([], snap)


def test_two_modules_in_one_slot_are_reported() -> None:
    load = full()
    twin = dataclasses.replace(load.modules[3], id=uuid.UUID(int=99))

    assert "load: slot 4 holds 2 module rows" in problems([], _load(modules=(*load.modules, twin)))


# ------------------------------------------------------------------- R3


@pytest.mark.parametrize(
    "state", [ArticleState(False, False), ArticleState(True, True)], ids=["draft", "superseded"]
)
def test_a_verified_module_with_an_unverified_article_is_reported(state: ArticleState) -> None:
    approval = entry(7)
    articles = {number: ArticleState(True, False) for number in EXPECTED_NUMBERS}
    articles["31B"] = state

    assert problems([approval], applied(approval, articles=articles)) == [
        "module 7: verified, but Article 31B is not verified and unsuperseded (R3)"
    ]


def test_r3_ignores_omitted_articles_and_unverified_modules() -> None:
    approval = entry(7)
    articles = {number: ArticleState(True, False) for number in EXPECTED_NUMBERS}
    articles["31D"] = ArticleState(False, False)
    articles["12"] = ArticleState(False, False)  # module 1 is still a draft

    assert problems([approval], applied(approval, articles=articles)) == []


# ------------------------------------------------------------------- review state


@pytest.mark.parametrize("status", ["in_review", "superseded", "retired"])
def test_a_status_the_workflow_never_sets_is_reported(status: str) -> None:
    modules = {**snapshot().modules, 3: dataclasses.replace(draft(3), status=status)}

    found = problems([], snapshot(modules=modules))

    assert f"module 3: status {status} is not draft, rejected or verified" in found


def test_a_review_no_ledger_decision_explains_is_reported() -> None:
    verified_outside = ModuleState(MODULE_IDS[3], "verified", REVIEWER, NOW)

    assert problems([], snapshot(modules={**snapshot().modules, 3: verified_outside})) == [
        "module 3: its stored status, reviewer or review time is not what its applied "
        "decisions leave (stored verified, expected draft)"
    ]


def test_a_draft_with_a_reviewer_or_a_review_time_is_reported() -> None:
    for changes in ({"reviewer_id": REVIEWER}, {"reviewed_at": NOW}):
        modules = {**snapshot().modules, 3: dataclasses.replace(draft(3), **changes)}
        assert any(
            p.startswith("module 3: its stored status")
            for p in problems([], snapshot(modules=modules))
        )


@pytest.mark.parametrize(
    ("state", "label"),
    [
        (draft(7), "tag present, still draft"),
        (ModuleState(MODULE_IDS[7], "verified", uuid.UUID(int=501), entry(7).reviewed), "reviewer"),
        (
            ModuleState(
                MODULE_IDS[7], "verified", REVIEWER, datetime(2026, 10, 11, 9, 0, 1, tzinfo=UTC)
            ),
            "review time",
        ),
        (ModuleState(MODULE_IDS[7], "rejected", REVIEWER, entry(7).reviewed), "status"),
    ],
)
def test_a_stored_state_its_applied_decision_does_not_explain_is_reported(
    state: ModuleState, label: str
) -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: state}, tagged=tagged(approval))

    assert any(p.startswith("module 7: its stored status") for p in problems([approval], snap)), (
        label
    )


@pytest.mark.parametrize(
    "rows",
    [
        lambda item: tagged(item)[:1],
        lambda item: (*tagged(item), tagged(item)[1]),
        lambda item: tagged(item, reviewer_id=uuid.UUID(int=501)),
        lambda item: tagged(item, created_at=datetime(2026, 10, 11, 9, 0, 1, tzinfo=UTC)),
    ],
    ids=["one row", "three rows", "another reviewer", "another time"],
)
def test_review_rows_that_are_not_the_decisions_are_reported(rows: Any) -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(approval)}, tagged=rows(approval))

    assert "line 1 (module 7): its tag is on review rows that are not this decision's two rows" in (
        problems([approval], snap)
    )


def test_a_tag_the_ledger_does_not_hold_is_reported() -> None:
    gone = entry(7, notes="A decision since removed from the ledger.")

    found = problems([], applied(gone))

    assert any(
        "module 7: review rows carry ledger tags the ledger does not hold" in p for p in found
    )


def test_a_later_decision_applied_before_an_earlier_one_is_reported() -> None:
    first, second = rejection(7), entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(second)}, tagged=tagged(second))

    assert "module 7: a later decision is applied before an earlier one" in problems(
        [first, second], snap
    )


def test_an_applied_decision_whose_reviewer_account_is_gone_is_reported() -> None:
    approval = entry(7)

    assert "line 1 (module 7): its reviewer account does not exist" in problems(
        [approval], applied(approval, reviewers={})
    )


def test_every_problem_is_reported_at_once_by_number_never_content() -> None:
    approval = entry(7)
    articles = {number: ArticleState(True, False) for number in EXPECTED_NUMBERS}
    articles["31A"] = ArticleState(False, False)
    modules = dict(applied(approval).modules)
    modules[2] = dataclasses.replace(draft(2), status="retired")
    snap = applied(approval, articles=articles)
    snap = dataclasses.replace(snap, modules={**snap.modules, 2: modules[2]})

    found = problems([approval], snap)

    assert found == [
        "module 2: status retired is not draft, rejected or verified",
        "module 2: its stored status, reviewer or review time is not what its applied "
        "decisions leave (stored retired, expected draft)",
        "module 7: verified, but Article 31A is not verified and unsuperseded (R3)",
    ]
    assert not any(LEARN.by_order()[7].title in p for p in found)


# ------------------------------------------------------------------- the command


class _Calls:
    def __init__(self) -> None:
        self.read_only: list[bool] = []
        self.locks: list[bool] = []


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Calls]:
    record = _Calls()

    @asynccontextmanager
    async def scope(url: str, *, read_only: bool) -> AsyncIterator[object]:
        assert url == "unused"
        record.read_only.append(read_only)
        yield object()

    monkeypatch.setattr(cli, "session_scope", scope)
    yield record


def _reader(monkeypatch: pytest.MonkeyPatch, calls: _Calls, snap: ReviewSnapshot) -> None:
    async def reader(
        session: object, part_iii: object, emails: object, *, lock: bool
    ) -> ReviewSnapshot:
        calls.locks.append(lock)
        return snap

    monkeypatch.setattr(cli, "read_review_snapshot", reader)


def _main(*args: str) -> int:
    return cli.main(list(args), url="unused", clock=lambda: NOW)


def _ledger(tmp_path: Path, *entries: LearnLedgerEntry) -> str:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text("".join(f"{e.model_dump_json()}\n" for e in entries), encoding="utf-8")
    return str(path)


def test_artifact_only_connects_nowhere(
    tmp_path: Path, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main("--artifact-only", "--ledger", str(tmp_path / "absent.jsonl")) == 0
    assert "OK: Learn records and module ledger valid" in capsys.readouterr().out
    stale = _ledger(tmp_path, entry(7, review_sha256="0" * 64))
    assert _main("--artifact-only", "--ledger", stale) == 1
    assert "FAILED: 1" in capsys.readouterr().out
    assert calls.read_only == []


def test_a_broken_artifact_or_ledger_is_refused_before_any_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text("{not json\n", encoding="utf-8")
    assert _main("--ledger", str(path)) == 1
    assert "Refused: module ledger line 1" in capsys.readouterr().err

    from scripts.part_iii.learn_artifact import LearnArtifactError

    def broken() -> None:
        raise LearnArtifactError("synthetic failure")

    monkeypatch.setattr(cli, "read_learn_artifact", broken)
    assert _main("--artifact-only") == 1
    assert calls.read_only == []


def test_the_database_check_is_read_only_and_unlocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _reader(monkeypatch, calls, snapshot())

    assert _main("--ledger", str(tmp_path / "absent.jsonl")) == 0
    assert calls.read_only == [True] and calls.locks == [False]
    assert "OK: Learn modules valid" in capsys.readouterr().out


def test_the_database_check_reports_every_problem(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outsider = ModuleState(MODULE_IDS[3], "verified", REVIEWER, NOW)
    _reader(monkeypatch, calls, snapshot(modules={**snapshot().modules, 3: outsider}))

    assert _main("--ledger", str(tmp_path / "absent.jsonl")) == 1
    out = capsys.readouterr().out
    assert "FAILED: 1" in out and "module 3: its stored status" in out


def test_article_ids_are_shared_with_the_load_tests() -> None:
    """The builders come from the load and review tests, so all three agree on the data."""
    assert set(ARTICLE_IDS) == set(EXPECTED_NUMBERS)
