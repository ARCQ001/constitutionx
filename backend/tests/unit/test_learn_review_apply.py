"""Applying the Learn module review ledger, and its command, without a database — ADR
0013 (A9, A10; addendum R2, R6, R7), REQ-CNT-002/006/009, REQ-REV-002/005.

The apply step and the command run against in-memory stand-ins that record what would be
written; nothing connects anywhere. Reviewers and decisions are synthetic
(``*@example.test``), never the Content Reviewer's.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

import scripts.apply_learn_module_reviews as cli
from app.db.models.content import ContentReview
from app.db.models.enums import ContentType, ReviewAction, VerificationStatus
from scripts.part_iii.learn_ledger import LearnLedgerEntry
from scripts.part_iii.learn_review import LearnReviewError, ReviewSnapshot, apply_learn_reviews
from tests.unit.learn_load_builders import MODULE_IDS
from tests.unit.learn_review_builders import (
    LEARN,
    NOW,
    REVIEWER,
    _rows,
    _Session,
    entry,
    left_by,
    plan,
    rejection,
    snapshot,
    tagged,
)

# ------------------------------------------------------------------- applying


def test_a_plan_with_a_problem_is_never_applied() -> None:
    session = _Session(_rows())
    bad = plan([entry(7, review_sha256="0" * 64)])

    with pytest.raises(LearnReviewError, match="stale"):
        asyncio.run(apply_learn_reviews(session, bad))  # type: ignore[arg-type]
    assert session.added == [] and session.flushes == 0


def test_applying_writes_two_review_rows_and_only_the_review_fields() -> None:
    rows = _rows()
    session = _Session(rows)
    first, second = rejection(7), entry(7)

    applied = asyncio.run(apply_learn_reviews(session, plan([first, second])))  # type: ignore[arg-type]

    reviews = [row for row in session.added if isinstance(row, ContentReview)]
    assert applied == 2 and len(reviews) == 4 and len(session.added) == 4
    assert [r.action for r in reviews] == [
        ReviewAction.SUBMITTED,
        ReviewAction.REJECTED,
        ReviewAction.SUBMITTED,
        ReviewAction.APPROVED,
    ]
    assert {r.content_type for r in reviews} == {ContentType.LEARNING_MODULE}
    assert {r.content_id for r in reviews} == {MODULE_IDS[7]}
    assert {r.reviewer_id for r in reviews} == {REVIEWER}
    assert all(f"[learn-ledger:{first.entry_id}]" in str(r.notes) for r in reviews[:2])
    assert f"review_sha256={second.review_sha256}" in str(reviews[3].notes)
    module = rows[MODULE_IDS[7]]
    assert module.verification_status is VerificationStatus.VERIFIED
    assert (module.reviewer_id, module.reviewed_at) == (REVIEWER, second.reviewed)
    committed = LEARN.by_order()[7]
    assert (module.title, module.topic, module.order_index) == (committed.title, committed.topic, 7)
    assert module.objective is None and module.body is None
    others = [row for key, row in rows.items() if key != MODULE_IDS[7]]
    assert all(row.verification_status is VerificationStatus.DRAFT for row in others)


def test_a_rejection_never_verifies() -> None:
    rows = _rows()

    asyncio.run(apply_learn_reviews(_Session(rows), plan([rejection(7)])))  # type: ignore[arg-type]

    assert rows[MODULE_IDS[7]].verification_status is VerificationStatus.REJECTED


def test_reapplying_an_applied_ledger_writes_nothing() -> None:
    approval = entry(7)
    snap = snapshot(modules={**snapshot().modules, 7: left_by(approval)}, tagged=tagged(approval))
    session = _Session(_rows())

    assert asyncio.run(apply_learn_reviews(session, plan([approval], snap))) == 0  # type: ignore[arg-type]
    assert session.added == []


# ------------------------------------------------------------------- the command


class _Calls:
    def __init__(self) -> None:
        self.read_only: list[bool] = []
        self.locks: list[bool] = []


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Calls]:
    record = _Calls()

    @asynccontextmanager
    async def scope(url: str, *, read_only: bool) -> AsyncIterator[_Session]:
        assert url == "unused"
        record.read_only.append(read_only)
        yield _Session(_rows())

    monkeypatch.setattr(cli, "session_scope", scope)
    yield record


def _reader(monkeypatch: pytest.MonkeyPatch, calls: _Calls, snap: ReviewSnapshot) -> None:
    async def reader(
        session: object, part_iii: object, emails: object, *, lock: bool
    ) -> ReviewSnapshot:
        calls.locks.append(lock)
        return snap

    monkeypatch.setattr(cli, "read_review_snapshot", reader)


def _ledger(tmp_path: Path, *entries: LearnLedgerEntry) -> str:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text("".join(f"{e.model_dump_json()}\n" for e in entries), encoding="utf-8")
    return str(path)


def _main(*args: str) -> int:
    return cli.main(list(args), url="unused", clock=lambda: NOW)


def test_check_needs_no_database(
    tmp_path: Path, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main("--check", "--ledger", _ledger(tmp_path, entry(7))) == 0
    assert "module ledger decisions: 1; problems: 0" in capsys.readouterr().out
    assert _main("--check", "--ledger", _ledger(tmp_path, entry(7, review_sha256="0" * 64))) == 1
    assert calls.read_only == []


def test_an_absent_or_empty_ledger_connects_nowhere(
    tmp_path: Path, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main("--ledger", str(tmp_path / "absent.jsonl")) == 0
    assert _main("--dry-run", "--ledger", _ledger(tmp_path)) == 0
    assert capsys.readouterr().out.count("nothing to apply") == 2
    assert calls.read_only == []


def test_a_malformed_ledger_is_refused_before_any_connection(
    tmp_path: Path, calls: _Calls, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "learn_modules.jsonl"
    path.write_text(json.dumps({"order_index": 7}) + "\n", encoding="utf-8")

    assert _main("--ledger", str(path)) == 1
    assert "Refused: module ledger line 1" in capsys.readouterr().err
    assert calls.read_only == []


def test_a_dry_run_is_read_only_unlocked_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _reader(monkeypatch, calls, snapshot())

    async def forbidden(*args: object) -> int:
        raise AssertionError("nothing may be applied")

    monkeypatch.setattr(cli, "apply_learn_reviews", forbidden)

    assert _main("--dry-run", "--ledger", _ledger(tmp_path, entry(7))) == 0
    assert calls.read_only == [True] and calls.locks == [False]
    assert "decisions to apply: 1" in capsys.readouterr().out


def test_a_problem_applies_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _reader(monkeypatch, calls, snapshot(reviewers={}))

    async def forbidden(*args: object) -> int:
        raise AssertionError("nothing may be applied")

    monkeypatch.setattr(cli, "apply_learn_reviews", forbidden)

    assert _main("--ledger", _ledger(tmp_path, entry(7))) == 1
    assert "Problems: nothing applied." in capsys.readouterr().out


def test_an_apply_locks_the_source_and_applies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    calls: _Calls,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _reader(monkeypatch, calls, snapshot())

    assert _main("--ledger", _ledger(tmp_path, rejection(7), entry(7))) == 0
    assert calls.read_only == [False] and calls.locks == [True]
    assert "Applied 2 decision(s)." in capsys.readouterr().out
