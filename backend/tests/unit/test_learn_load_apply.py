"""Applying the Learn module load plan, and its command, without a database — ADR 0013
(A7, A8; addendum R1, R5, R6).

The apply step and the command run against in-memory stand-ins that record what would be
written; nothing connects anywhere. Snapshots come from ``learn_load_builders``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import pytest

import scripts.load_learn_modules as cli
from app.db.models.content import ContentRelation, ContentReview, LearningModule
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from scripts.part_iii.learn_load import (
    LearnLoadError,
    LearnLoadPlan,
    LearnSnapshot,
    apply_learn_load,
    plan_learn_load,
)
from tests.unit.learn_load_builders import ARTICLE_IDS, LEARN, NOT_LINKED, SOURCE, empty, full

# ------------------------------------------------------------------- applying


class _Session:
    """Records what would be written; gives each new row an id on flush, as the database would."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.flushes = 0

    def add(self, row: object) -> None:
        self.added.append(row)

    def add_all(self, rows: Any) -> None:
        self.added.extend(rows)

    async def flush(self) -> None:
        self.flushes += 1
        for row in self.added:
            if isinstance(row, LearningModule) and getattr(row, "id", None) is None:
                row.id = uuid.uuid4()


def test_a_plan_with_a_conflict_is_never_applied() -> None:
    session = _Session()
    plan = plan_learn_load(LearnSnapshot(source=None), LEARN)

    with pytest.raises(LearnLoadError, match="not loaded"):
        asyncio.run(apply_learn_load(session, LEARN, plan))  # type: ignore[arg-type]
    assert session.added == [] and session.flushes == 0


def test_applying_inserts_drafts_and_explains_relations_only() -> None:
    session = _Session()

    inserted = asyncio.run(
        apply_learn_load(session, LEARN, plan_learn_load(empty(), LEARN))  # type: ignore[arg-type]
    )

    modules = [row for row in session.added if isinstance(row, LearningModule)]
    relations = [row for row in session.added if isinstance(row, ContentRelation)]
    assert inserted == (8, 27) and len(session.added) == 35
    assert not [row for row in session.added if isinstance(row, ContentReview)]
    assert [m.order_index for m in modules] == list(range(1, 9))
    for module, committed in zip(modules, LEARN.modules, strict=True):
        assert (module.title, module.topic, module.source_id) == (
            committed.title,
            committed.topic,
            SOURCE,
        )
        assert module.objective is None and module.body is None
        assert module.verification_status is VerificationStatus.DRAFT
        assert module.reviewer_id is None and module.reviewed_at is None
    assert {(r.from_type, r.relation_type, r.to_type) for r in relations} == {
        (ContentType.LEARNING_MODULE, RelationType.EXPLAINS, ContentType.ARTICLE)
    }
    assert not {r.to_id for r in relations} & NOT_LINKED
    by_module = {m.id: m.order_index for m in modules}
    assert [ARTICLE_IDS_BY_ID[r.to_id] for r in relations if by_module[r.from_id] == 7] == [
        "31A",
        "31B",
        "31C",
    ]


ARTICLE_IDS_BY_ID = {article_id: number for number, article_id in ARTICLE_IDS.items()}


# ------------------------------------------------------------------- the command


class _Calls:
    def __init__(self) -> None:
        self.read_only: list[bool] = []
        self.locks: list[bool] = []
        self.applied = 0


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Calls]:
    record = _Calls()

    @asynccontextmanager
    async def scope(url: str, *, read_only: bool) -> AsyncIterator[_Session]:
        assert url == "unused"
        record.read_only.append(read_only)
        yield _Session()

    monkeypatch.setattr(cli, "session_scope", scope)
    yield record


def _snapshot_reader(
    monkeypatch: pytest.MonkeyPatch, calls: _Calls, snapshot: LearnSnapshot
) -> None:
    async def reader(session: object, part_iii: object, *, lock: bool) -> LearnSnapshot:
        calls.locks.append(lock)
        return snapshot

    monkeypatch.setattr(cli, "read_snapshot", reader)


def _no_apply(monkeypatch: pytest.MonkeyPatch) -> None:
    async def forbidden(*args: object) -> tuple[int, int]:
        raise AssertionError("nothing may be applied")

    monkeypatch.setattr(cli, "apply_learn_load", forbidden)


def test_a_broken_artifact_is_refused_before_any_connection(
    monkeypatch: pytest.MonkeyPatch, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.part_iii.learn_artifact import LearnArtifactError

    def broken() -> None:
        raise LearnArtifactError("synthetic failure")

    monkeypatch.setattr(cli, "read_learn_artifact", broken)

    assert cli.main([], url="unused") == 1
    assert calls.read_only == []
    assert "Refused: synthetic failure" in capsys.readouterr().err


def test_a_dry_run_is_read_only_unlocked_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    _snapshot_reader(monkeypatch, calls, empty())
    _no_apply(monkeypatch)

    assert cli.main(["--dry-run"], url="unused") == 0
    assert calls.read_only == [True] and calls.locks == [False]
    assert "insert as draft: 8 module(s)" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("snapshot", "code", "said"), [(full(), 0, "No changes."), (empty(), 1, "Changes found.")]
)
def test_expect_no_changes_is_read_only_and_fails_on_any_insert(
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
    snapshot: LearnSnapshot,
    code: int,
    said: str,
) -> None:
    _snapshot_reader(monkeypatch, calls, snapshot)
    _no_apply(monkeypatch)

    assert cli.main(["--expect-no-changes"], url="unused") == code
    assert calls.read_only == [True] and calls.locks == [False]
    assert said in capsys.readouterr().out


def test_a_conflict_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    _snapshot_reader(monkeypatch, calls, LearnSnapshot(source=None))
    _no_apply(monkeypatch)

    assert cli.main([], url="unused") == 1
    assert "Conflicts: nothing loaded." in capsys.readouterr().out


def test_a_write_run_locks_the_source_and_inserts(
    monkeypatch: pytest.MonkeyPatch, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    _snapshot_reader(monkeypatch, calls, empty())

    assert cli.main([], url="unused") == 0
    assert calls.read_only == [False] and calls.locks == [True]
    assert "Inserted 8 draft module(s) and 27 relation(s); none verified." in (
        capsys.readouterr().out
    )


def test_dry_run_and_expect_no_changes_cannot_be_combined(calls: _Calls) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--dry-run", "--expect-no-changes"], url="unused")
    assert calls.read_only == []


def test_the_plan_type_is_frozen() -> None:
    plan = plan_learn_load(empty(), LEARN)

    assert isinstance(plan, LearnLoadPlan)
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.inserts = ()  # type: ignore[misc]


def test_only_a_write_run_locks_the_source_row() -> None:
    """R6: the source row is read FOR UPDATE in a write run; a read-only run cannot lock."""
    from sqlalchemy.dialects import postgresql

    from scripts.part_iii.learn_load import _source_query

    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    locked = str(_source_query(lock=True).compile(dialect=dialect))
    unlocked = str(_source_query(lock=False).compile(dialect=dialect))

    assert locked.rstrip().endswith("FOR UPDATE") and "content_source" in locked
    assert "FOR UPDATE" not in unlocked
