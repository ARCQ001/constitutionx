"""In-memory stand-ins for the gamification and progress repositories.

They keep the database's rules that the services rely on — one ledger row per key,
one progress row per item, forward-only merges — so the services' decisions can be
tested without PostgreSQL. The real SQL is exercised by ``tests/progress/``.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.core.idempotency import Cached
from app.db.models.enums import ContentType, IdempotencyEndpoint, ProgressStatus
from app.db.models.identity import RequestIdempotency
from app.domain.gamification.xp_table import Award
from app.repositories.gamification_repo import Totals
from app.repositories.progress_repo import ItemState

NOW = datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
TOTALS_ID = uuid.UUID(int=500)


@dataclass
class LedgerRow:
    key: str
    award: Award
    at: datetime


@dataclass
class FakeGamificationRepo:
    xp_total: int = 0
    streak_days: int = 0
    last_activity_date: date | None = None
    offset: int | None = 0
    ledger: list[LedgerRow] = field(default_factory=list)
    saves: int = 0
    locks: int = 0

    async def lock_totals(self, _user_id: uuid.UUID) -> Totals:
        self.locks += 1
        return Totals(
            TOTALS_ID, self.xp_total, self.streak_days, self.last_activity_date, self.offset
        )

    async def save_totals(
        self, totals_id: uuid.UUID, *, xp_total: int, streak_days: int, last_activity: date | None
    ) -> None:
        assert totals_id == TOTALS_ID
        self.saves += 1
        self.xp_total, self.streak_days, self.last_activity_date = (
            xp_total,
            streak_days,
            last_activity,
        )

    async def insert_award(
        self, _user_id: uuid.UUID, award: Award, *, key: str, at: datetime
    ) -> bool:
        if any(row.key == key for row in self.ledger):
            return False
        self.ledger.append(LedgerRow(key, award, at))
        return True

    async def repeat_xp_since(self, _user_id: uuid.UUID, since: datetime) -> int:
        return sum(r.award.amount for r in self.ledger if r.award.is_repeat and r.at > since)

    async def awarded_at(self, _user_id: uuid.UUID, activity_id: str, at: datetime) -> int:
        return sum(
            r.award.amount for r in self.ledger if r.award.activity_id == activity_id and r.at == at
        )

    async def summary(self, _user_id: uuid.UUID) -> tuple[int, int, date | None, int | None]:
        return self.xp_total, self.streak_days, self.last_activity_date, self.offset

    async def ledger_total(self, _user_id: uuid.UUID) -> int:
        return sum(row.award.amount for row in self.ledger)


@dataclass
class FakeProgressRepo:
    items: dict[tuple[ContentType, uuid.UUID], ItemState] = field(default_factory=dict)
    writes: int = 0

    async def find_item(
        self, _user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> ItemState | None:
        return self.items.get((content_type, content_id))

    async def merge_item(
        self,
        _user_id: uuid.UUID,
        content_type: ContentType,
        content_id: uuid.UUID,
        state: ItemState,
        *,
        at: datetime,  # noqa: ARG002 - the repository's keyword
    ) -> ItemState:
        self.writes += 1
        old = self.items.get((content_type, content_id))
        if old is not None:
            order = list(ProgressStatus).index
            scores = [s for s in (old.score, state.score) if s is not None]
            state = replace(
                state,
                status=max(old.status, state.status, key=order),
                score=max(scores) if scores else None,
                completed_at=old.completed_at or state.completed_at,
            )
        self.items[(content_type, content_id)] = state
        return state

    async def count(self, _user_id: uuid.UUID, content_types: Collection[ContentType]) -> int:
        return sum(1 for (kind, _) in self.items if kind in content_types)


def score(value: str) -> Decimal:
    return Decimal(value)


@dataclass
class FakeRecords:
    """``request_idempotency``: one row per (user, endpoint, key); a second insert fails
    like the unique constraint would."""

    rows: dict[tuple[uuid.UUID, IdempotencyEndpoint, str], RequestIdempotency] = field(
        default_factory=dict
    )
    finds: int = 0

    async def find(
        self, user_id: uuid.UUID, endpoint: IdempotencyEndpoint, key: str
    ) -> RequestIdempotency | None:
        self.finds += 1
        return self.rows.get((user_id, endpoint, key))

    async def insert(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: IdempotencyEndpoint,
        key: str,
        payload_fingerprint: str,
        at: datetime,
        **values: Any,
    ) -> None:
        if (user_id, endpoint, key) in self.rows:
            raise AssertionError("unique (user_id, endpoint, idempotency_key) violated")
        self.rows[(user_id, endpoint, key)] = RequestIdempotency(
            user_id=user_id,
            endpoint=endpoint,
            idempotency_key=key,
            payload_fingerprint=payload_fingerprint,
            created_at=at,
            **values,
        )


@dataclass
class FakeCache:
    """The Redis result cache; ``lost()`` forgets everything, as eviction or expiry would."""

    entries: dict[tuple[IdempotencyEndpoint, uuid.UUID, str], Cached] = field(default_factory=dict)
    fail_writes: bool = False
    puts: int = 0

    async def get(
        self, endpoint: IdempotencyEndpoint, user_id: uuid.UUID, key: str
    ) -> Cached | None:
        return self.entries.get((endpoint, user_id, key))

    async def put(
        self,
        endpoint: IdempotencyEndpoint,
        user_id: uuid.UUID,
        key: str,
        payload_fingerprint: str,
        result: Any,
    ) -> None:
        self.puts += 1
        if not self.fail_writes:
            self.entries[(endpoint, user_id, key)] = Cached(payload_fingerprint, result)

    def lost(self) -> None:
        self.entries.clear()


class FakeSession:
    """Counts commits."""

    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1
