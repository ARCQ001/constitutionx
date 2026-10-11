"""Planning and applying the Learn module load, without a database — ADR 0013 (A7, A8;
addendum R1, R5, R6).

The planner is pure: each test builds a snapshot of what a database would hold. The
apply step and the command run against in-memory stand-ins that record what would be
written; nothing connects anywhere.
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
from scripts.part_iii.articles import EXPECTED_NUMBERS
from scripts.part_iii.learn_artifact import read_learn_artifact
from scripts.part_iii.learn_load import (
    LearnLoadError,
    LearnLoadPlan,
    LearnSnapshot,
    StoredArticle,
    StoredModule,
    StoredRelation,
    StoredSource,
    apply_learn_load,
    plan_learn_load,
)
from scripts.part_iii.source import SOURCE_ROW

LEARN = read_learn_artifact()
SOURCE = uuid.UUID(int=1)
OTHER_SOURCE = uuid.UUID(int=2)
ARTICLE_IDS = {
    number: uuid.uuid5(uuid.NAMESPACE_URL, f"article/{number}") for number in EXPECTED_NUMBERS
}
MODULE_IDS = {order: uuid.uuid5(uuid.NAMESPACE_URL, f"module/{order}") for order in range(1, 9)}
NOT_LINKED = {ARTICLE_IDS[number] for number in ("31", "31D", "32A")}


def _source(**changes: Any) -> StoredSource:
    return dataclasses.replace(StoredSource(SOURCE, str(SOURCE_ROW["checksum"]), ()), **changes)


def _articles() -> dict[str, StoredArticle]:
    return {number: StoredArticle(ARTICLE_IDS[number], number, True) for number in EXPECTED_NUMBERS}


def empty() -> LearnSnapshot:
    """Part III loaded for the approved source; no module and no relation yet."""
    return LearnSnapshot(source=_source(), articles=_articles())


def _module(order: int, **changes: Any) -> StoredModule:
    committed = LEARN.by_order()[order]
    row = StoredModule(
        MODULE_IDS[order], order, committed.title, committed.topic, None, None, "draft"
    )
    return dataclasses.replace(row, **changes)


def _relation(module_id: uuid.UUID, article_id: uuid.UUID, **changes: Any) -> StoredRelation:
    relation = StoredRelation(
        uuid.uuid5(uuid.NAMESPACE_URL, f"{module_id}->{article_id}"),
        "learning_module",
        module_id,
        "article",
        article_id,
        "explains",
    )
    return dataclasses.replace(relation, **changes)


def full() -> LearnSnapshot:
    """What a completed load leaves: the eight modules and their 27 relations."""
    relations = tuple(
        _relation(MODULE_IDS[module.order_index], ARTICLE_IDS[number])
        for module in LEARN.modules
        for number in module.article_numbers
    )
    return LearnSnapshot(
        source=_source(),
        articles=_articles(),
        modules=tuple(_module(order) for order in range(1, 9)),
        relations=relations,
        module_sources=dict.fromkeys(MODULE_IDS.values(), SOURCE),
        article_sources=dict.fromkeys(ARTICLE_IDS.values(), SOURCE),
    )


def _with(snapshot: LearnSnapshot, **changes: Any) -> LearnSnapshot:
    return dataclasses.replace(snapshot, **changes)


def _conflicts(snapshot: LearnSnapshot) -> tuple[str, ...]:
    return plan_learn_load(snapshot, LEARN).conflicts


# ------------------------------------------------------------------- what to insert


def test_an_empty_database_plans_eight_drafts_and_27_relations() -> None:
    plan = plan_learn_load(empty(), LEARN)

    assert plan.ok and plan.source_id == SOURCE
    assert plan.inserts == tuple(range(1, 9)) and plan.unchanged == ()
    assert plan.relation_inserts == 27
    assert plan.links[7] == tuple(ARTICLE_IDS[n] for n in ("31A", "31B", "31C"))
    assert plan.links[8] == tuple(ARTICLE_IDS[n] for n in ("32", "33", "34", "35"))
    assert not {article for ids in plan.links.values() for article in ids} & NOT_LINKED


def test_a_completed_load_plans_no_change() -> None:
    plan = plan_learn_load(full(), LEARN)

    assert plan.ok and plan.inserts == () and plan.unchanged == tuple(range(1, 9))
    assert plan.relation_inserts == 0


def test_a_partial_load_gets_only_the_missing_modules() -> None:
    snapshot = full()
    kept = tuple(row for row in snapshot.modules if row.order_index in (1, 2))
    relations = tuple(r for r in snapshot.relations if r.from_id in (MODULE_IDS[1], MODULE_IDS[2]))

    plan = plan_learn_load(_with(snapshot, modules=kept, relations=relations), LEARN)

    assert plan.ok and plan.unchanged == (1, 2) and plan.inserts == (3, 4, 5, 6, 7, 8)


def test_draft_articles_are_linked_and_a_verified_module_is_left_alone() -> None:
    """R1: the load needs the linked Articles loaded and identical, not verified; a module
    that is present and identical is left alone whatever its status."""
    snapshot = full()
    modules = (_module(1, status="verified"), *snapshot.modules[1:])

    plan = plan_learn_load(_with(snapshot, modules=modules), LEARN)

    assert plan.ok and plan.unchanged == tuple(range(1, 9))
    assert not hasattr(StoredArticle, "status")  # the load does not even read it


# ------------------------------------------------------------------- source and Articles


def test_a_missing_source_refuses_the_load() -> None:
    assert _conflicts(LearnSnapshot(source=None)) == (
        "the Part III source row is not loaded: run scripts.load_part_iii first",
    )


def test_a_source_with_other_values_or_checksum_refuses_the_load() -> None:
    conflicts = _conflicts(_with(empty(), source=_source(conflicts=("version differs",))))
    assert "source: version differs" in conflicts

    conflicts = _conflicts(_with(empty(), source=_source(checksum="sha256:" + "0" * 64)))
    assert "source: its checksum is not the module records' source_checksum" in conflicts


def test_a_linked_article_missing_or_changed_refuses_the_load() -> None:
    articles = _articles()
    del articles["21A"]
    assert "module 3: Article 21A is not loaded" in _conflicts(_with(empty(), articles=articles))

    articles = _articles()
    articles["31B"] = StoredArticle(ARTICLE_IDS["31B"], "31B", False)
    assert "module 7: Article 31B differs from its committed record" in _conflicts(
        _with(empty(), articles=articles)
    )


def test_an_omitted_article_being_absent_does_not_matter() -> None:
    """31, 31D and 32A are never linked, so the load never needs them."""
    articles = {n: a for n, a in _articles().items() if n not in ("31", "31D", "32A")}

    assert plan_learn_load(_with(empty(), articles=articles), LEARN).ok


# ------------------------------------------------------------------- module rows and slots


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "Saving of Certain Laws"},
        {"topic": "FUNDAMENTAL RIGHTS"},
        {"objective": "Invented text"},
        {"body": "Invented text"},
    ],
)
def test_a_module_that_differs_refuses_the_load_whatever_its_status(
    changes: dict[str, Any],
) -> None:
    snapshot = full()
    for status in ("draft", "verified"):
        modules = (*snapshot.modules[:6], _module(7, status=status, **changes), snapshot.modules[7])
        assert f"module 7: differs from its committed record ({status})" in _conflicts(
            _with(snapshot, modules=modules)
        )


def test_two_modules_in_one_slot_refuse_the_load() -> None:
    snapshot = full()
    twin = _module(4, id=uuid.UUID(int=99))

    conflicts = _conflicts(_with(snapshot, modules=(*snapshot.modules, twin)))

    assert "slot 4 holds 2 module rows" in conflicts


@pytest.mark.parametrize("order_index", [None, 0, 9, -1])
def test_a_module_outside_the_eight_slots_refuses_the_load(order_index: int | None) -> None:
    stray = _module(1, id=uuid.UUID(int=98), order_index=order_index)

    conflicts = _conflicts(_with(full(), modules=(*full().modules, stray)))

    assert f"a module row ({uuid.UUID(int=98)}) is in no slot 1-8" in conflicts


# ------------------------------------------------------------------- relations (A7, R5)


def _replace_relation(index: int, relation: StoredRelation) -> LearnSnapshot:
    snapshot = full()
    relations = list(snapshot.relations)
    relations[index] = relation
    return _with(snapshot, relations=tuple(relations))


def test_a_missing_or_extra_relation_refuses_the_load() -> None:
    snapshot = full()
    missing = _with(snapshot, relations=snapshot.relations[:-1])
    assert "module 8: its relations are not the committed Articles" in _conflicts(missing)

    extra = _with(
        snapshot, relations=(*snapshot.relations, _relation(MODULE_IDS[7], ARTICLE_IDS["31D"]))
    )
    assert "module 7: its relations are not the committed Articles" in _conflicts(extra)


def test_a_relation_moved_to_another_article_refuses_the_load() -> None:
    """R5: membership, not order — 31B swapped for 31D is a missing and an extra link."""
    index = next(i for i, r in enumerate(full().relations) if r.to_id == ARTICLE_IDS["31B"])
    moved = _replace_relation(index, _relation(MODULE_IDS[7], ARTICLE_IDS["31D"]))

    assert "module 7: its relations are not the committed Articles" in _conflicts(moved)


@pytest.mark.parametrize(
    ("changes", "shape"),
    [
        (
            {"from_type": "article", "to_type": "learning_module"},
            "('article', 'explains', 'learning_module')",
        ),
        ({"relation_type": "related"}, "('learning_module', 'related', 'article')"),
        ({"to_type": "concept"}, "('learning_module', 'explains', 'concept')"),
        ({"to_type": "learning_module"}, "('learning_module', 'explains', 'learning_module')"),
    ],
)
def test_a_relation_of_another_shape_refuses_the_load(changes: dict[str, Any], shape: str) -> None:
    relation = dataclasses.replace(full().relations[0], **changes)

    conflicts = _conflicts(_replace_relation(0, relation))

    assert f"relation {relation.id}: {shape} is not (learning_module, explains, article)" in (
        conflicts
    )
    assert "module 1: its relations are not the committed Articles" in conflicts


def test_a_dangling_relation_refuses_the_load() -> None:
    nowhere = uuid.UUID(int=77)
    from_nothing = _relation(nowhere, ARTICLE_IDS["12"])
    snapshot = _with(full(), relations=(*full().relations, from_nothing))
    assert f"relation {from_nothing.id}: from a learning_module that does not exist" in (
        _conflicts(snapshot)
    )

    to_nothing = _relation(MODULE_IDS[1], nowhere)
    snapshot = _with(full(), relations=(*full().relations, to_nothing))
    conflicts = _conflicts(snapshot)
    assert f"relation {to_nothing.id}: to an article that does not exist" in conflicts


def test_a_relation_reaching_another_source_refuses_the_load() -> None:
    foreign_article = uuid.UUID(int=55)
    snapshot = full()
    reaching = _relation(MODULE_IDS[1], foreign_article)
    snapshot = _with(
        snapshot,
        relations=(*snapshot.relations, reaching),
        article_sources={**snapshot.article_sources, foreign_article: OTHER_SOURCE},
    )
    assert f"relation {reaching.id}: to an article of another source" in _conflicts(snapshot)

    foreign_module = uuid.UUID(int=56)
    snapshot = full()
    from_foreign = _relation(foreign_module, ARTICLE_IDS["12"])
    snapshot = _with(
        snapshot,
        relations=(*snapshot.relations, from_foreign),
        module_sources={**snapshot.module_sources, foreign_module: OTHER_SOURCE},
    )
    assert f"relation {from_foreign.id}: from a learning_module of another source" in (
        _conflicts(snapshot)
    )


def test_a_duplicated_relation_refuses_the_load() -> None:
    snapshot = full()
    twin = dataclasses.replace(snapshot.relations[0], id=uuid.UUID(int=66))

    conflicts = _conflicts(_with(snapshot, relations=(*snapshot.relations, twin)))

    assert "module 1: its relations are not the committed Articles" in conflicts


def test_every_conflict_is_reported_at_once() -> None:
    snapshot = full()
    modules = (
        _module(1, title="Generals"),
        *snapshot.modules[1:],
        _module(4, id=uuid.UUID(int=99)),
    )

    conflicts = _conflicts(_with(snapshot, modules=modules, relations=snapshot.relations[:-1]))

    assert conflicts == (
        "slot 4 holds 2 module rows",
        "module 1: differs from its committed record (draft)",
        "module 8: its relations are not the committed Articles",
    )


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
