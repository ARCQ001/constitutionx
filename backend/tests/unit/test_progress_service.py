"""Recording progress events — REQ-PRG-002, REQ-CACHE-006/008, REQ-XP-004 to REQ-XP-006,
§9.5 durable idempotency (spec v3.4, ADR 0014).

No database: in-memory repositories keep the database's rules (one durable record per
key, one ledger row per key, forward-only merges). The real SQL, locks and concurrency
run in ``tests/progress/``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.core.errors import AppError, ErrorCode
from app.core.idempotency import Endpoint
from app.db.models.enums import ContentType, ProgressStatus
from app.domain.gamification.xp_table import FIRST_AWARD, REPEAT_AWARD, Activity
from app.repositories.progress_repo import ItemState
from app.schemas.progress import ProgressEventRequest, ProgressEventResult
from app.services.gamification_service import GamificationService
from app.services.progress_service import ProgressService
from tests.unit.reward_fakes import (
    NOW,
    FakeCache,
    FakeGamificationRepo,
    FakeProgressRepo,
    FakeRecords,
    FakeSession,
)

USER = uuid.UUID(int=1)
MODULE = uuid.UUID(int=2)
ARTICLE = uuid.UUID(int=3)
OTHER_MODULE = uuid.UUID(int=4)
EVENT_ID = str(uuid.UUID(int=99))


class Served:
    def __init__(self, *ids: uuid.UUID) -> None:
        self.ids = set(ids)

    async def find(self, content_id: uuid.UUID) -> object | None:
        return object() if content_id in self.ids else None


@dataclass
class World:
    service: ProgressService
    session: FakeSession
    rewards: FakeGamificationRepo
    progress: FakeProgressRepo
    records: FakeRecords
    cache: FakeCache
    clock: dict[str, datetime]


@pytest.fixture
def world() -> World:
    session, rewards, progress = FakeSession(), FakeGamificationRepo(), FakeProgressRepo()
    records, cache, clock = FakeRecords(), FakeCache(), {"now": NOW}
    gamification = GamificationService(rewards, clock=lambda: clock["now"])  # type: ignore[arg-type]
    service = ProgressService(session, progress, gamification, records, cache)  # type: ignore[arg-type]
    service._learn = Served(MODULE, OTHER_MODULE)  # type: ignore[assignment]
    service._articles = Served(ARTICLE)  # type: ignore[assignment]
    return World(service, session, rewards, progress, records, cache, clock)


def _event(event_type: str = "completed", content: str = "learn_module", **changes: Any) -> Any:
    values: dict[str, Any] = {
        "event_id": EVENT_ID,
        "event_type": event_type,
        "module": "learn" if content == "learn_module" else "articles",
        "content_type": content,
        "content_id": str(MODULE if content == "learn_module" else ARTICLE),
        "occurred_at": "2026-10-01T00:00:00Z",
    }
    return ProgressEventRequest.model_validate({**values, **changes})


async def _record(world: World, key: str, event: Any) -> Any:
    return await world.service.record(USER, key, event)


async def test_a_first_completion_is_applied_and_recorded_durably(world: World) -> None:
    recorded = await _record(world, "key-00000001", _event())

    assert not recorded.replayed
    assert recorded.result.model_dump(mode="json") == {
        "content_type": "learn_module",
        "content_id": str(MODULE),
        "status": "completed",
        "completed_at": "2026-10-12T09:30:00Z",  # the server's clock, not occurred_at
        "xp_awarded": FIRST_AWARD[Activity.LESSON],
        "xp_total": FIRST_AWARD[Activity.LESSON],
        "streak_days": 1,
    }
    assert world.session.commits == 1
    ((_, endpoint, _), row) = next(iter(world.records.rows.items()))
    assert endpoint is Endpoint.PROGRESS_EVENTS
    assert (row.content_type, row.content_id, row.xp_awarded) == (
        ContentType.LEARNING_MODULE,
        MODULE,
        FIRST_AWARD[Activity.LESSON],
    )
    assert len(row.payload_fingerprint) == 64


async def test_a_repeat_returns_the_original_and_applies_nothing(world: World) -> None:
    first = (await _record(world, "key-00000001", _event())).result

    again = await _record(world, "key-00000001", _event())

    assert again.replayed and again.result == first
    assert (world.session.commits, world.rewards.locks) == (1, 1)


@pytest.mark.parametrize("days_later", [0, 1, 30], ids=["same day", "next day", "30 days"])
async def test_after_the_cache_is_lost_a_retry_returns_the_original_at_any_age(
    world: World, days_later: int
) -> None:
    """The durable record answers: the same result, including the XP it earned then, and
    no repeat award — at any delay an offline queue may have."""
    first = (await _record(world, "key-00000001", _event())).result
    world.cache.lost()
    world.clock["now"] = NOW + timedelta(days=days_later)

    again = await _record(world, "key-00000001", _event())

    assert again.replayed and again.result == first
    assert world.rewards.xp_total == FIRST_AWARD[Activity.LESSON]
    assert len(world.rewards.ledger) == 1
    assert world.session.commits == 1


@pytest.mark.parametrize("cache_lost", [False, True], ids=["cached", "cache lost"])
async def test_the_key_with_another_payload_is_409_however_old(
    world: World, cache_lost: bool
) -> None:
    await _record(world, "key-00000001", _event())
    if cache_lost:
        world.cache.lost()

    for changed in (
        _event(content_id=str(OTHER_MODULE)),  # another target resource
        _event(event_type="started"),
        _event(event_id=str(uuid.uuid4())),
    ):
        with pytest.raises(AppError) as raised:
            await _record(world, "key-00000001", changed)
        assert raised.value.code is ErrorCode.CONFLICT_IDEMPOTENCY_KEY_REUSED

    assert world.session.commits == 1


async def test_completing_again_under_a_new_key_earns_the_reduced_award(world: World) -> None:
    await _record(world, "key-00000001", _event())

    again = await _record(world, "key-00000002", _event(event_id=str(uuid.uuid4())))

    assert again.result.xp_awarded == REPEAT_AWARD[Activity.LESSON]
    assert world.rewards.xp_total == await world.rewards.ledger_total(USER)


async def test_a_late_started_never_undoes_a_completion(world: World) -> None:
    done = await _record(world, "key-00000001", _event("completed"))
    writes = world.progress.writes

    late = await _record(world, "key-00000002", _event("started"))

    assert late.result.status is ProgressStatus.COMPLETED
    assert late.result.completed_at == done.result.completed_at
    assert (late.result.xp_awarded, world.progress.writes) == (0, writes)


async def test_started_then_completed_moves_forward_and_awards_once(world: World) -> None:
    started = await _record(world, "key-00000001", _event("started", "article"))
    completed = await _record(world, "key-00000002", _event("completed", "article"))

    assert (started.result.status, started.result.xp_awarded) == (ProgressStatus.IN_PROGRESS, 0)
    assert completed.result.xp_awarded == FIRST_AWARD[Activity.ARTICLE]


async def test_content_not_served_is_404_and_leaves_the_key_free(world: World) -> None:
    with pytest.raises(AppError) as raised:
        await _record(world, "key-00000001", _event(content_id=str(uuid.uuid4())))

    assert raised.value.code is ErrorCode.RESOURCE_NOT_FOUND
    assert (world.rewards.locks, world.session.commits, world.records.rows) == (0, 0, {})
    corrected = await _record(world, "key-00000001", _event())
    assert not corrected.replayed and corrected.result.xp_awarded > 0


async def test_a_rolled_back_repeat_keeps_its_reward_on_retry(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A genuine repeat whose transaction fails leaves no durable record, so the retry
    with the same key is a first request and still earns the repeat award."""
    await _record(world, "key-00000001", _event())
    real_insert = world.records.insert

    async def failing(**_: Any) -> None:
        raise RuntimeError("the transaction fails before its commit")

    monkeypatch.setattr(world.records, "insert", failing)
    repeat = _event(event_id=str(uuid.uuid4()))
    with pytest.raises(RuntimeError):
        await _record(world, "key-00000002", repeat)
    # The real transaction would roll back; undo what the fakes kept.
    world.rewards.ledger.pop()
    world.rewards.xp_total = FIRST_AWARD[Activity.LESSON]
    monkeypatch.setattr(world.records, "insert", real_insert)

    retried = await _record(world, "key-00000002", repeat)

    assert not retried.replayed
    assert retried.result.xp_awarded == REPEAT_AWARD[Activity.LESSON]  # not under-awarded
    assert world.rewards.xp_total == await world.rewards.ledger_total(USER)


async def test_a_cache_write_failure_after_commit_changes_nothing(world: World) -> None:
    world.cache.fail_writes = True

    first = (await _record(world, "key-00000001", _event())).result
    again = await _record(world, "key-00000001", _event())

    assert again.replayed and again.result == first  # from the durable record
    assert world.session.commits == 1


async def test_a_twin_that_committed_during_the_lock_wait_is_a_repeat(world: World) -> None:
    first = (await _record(world, "key-00000001", _event())).result
    world.cache.lost()
    real, looked = world.records.find, {"n": 0}

    async def committed_meanwhile(*args: Any) -> Any:
        looked["n"] += 1
        return None if looked["n"] == 1 else await real(*args)

    world.records.find = committed_meanwhile  # type: ignore[method-assign, assignment]

    again = await _record(world, "key-00000001", _event())

    assert again.replayed and again.result == first
    assert (looked["n"], world.session.commits) == (2, 1)


async def test_keys_are_separate_per_user(world: World) -> None:
    await _record(world, "key-00000001", _event())

    other = await world.service.record(uuid.uuid4(), "key-00000001", _event())

    assert not other.replayed


async def test_the_streak_grows_on_consecutive_days(world: World) -> None:
    world.rewards.streak_days, world.rewards.last_activity_date = 2, NOW.date() - timedelta(days=1)

    result = (await _record(world, "key-00000001", _event("started"))).result

    assert result.streak_days == 3


async def test_an_in_progress_item_completes_with_the_full_award(world: World) -> None:
    world.progress.items[(ContentType.LEARNING_MODULE, MODULE)] = ItemState(
        ProgressStatus.IN_PROGRESS, None, None
    )

    result = (await _record(world, "key-00000001", _event())).result

    assert result.xp_awarded == FIRST_AWARD[Activity.LESSON]
    assert result.completed_at == NOW


def test_the_result_round_trips_through_its_cached_json() -> None:
    result = ProgressEventResult(
        content_type="article",  # type: ignore[arg-type]
        content_id=ARTICLE,
        status=ProgressStatus.COMPLETED,
        completed_at=NOW,
        xp_awarded=5,
        xp_total=5,
        streak_days=1,
    )

    assert ProgressEventResult.model_validate(result.model_dump(mode="json")) == result
