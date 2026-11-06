"""Job leases for long-running worker jobs (documents: extraction/OCR; videos: transcoding).

No new column: a row's ``updated_at`` is the fencing token.

- **Claim**: one conditional ``UPDATE … SET status = <processing>, updated_at = clock_timestamp()
  WHERE id = … AND status = <uploaded> RETURNING updated_at``. Only one worker can win; the
  returned value is its lease stamp.
- **Heartbeat**: while the job runs, every ``HEARTBEAT_SECONDS`` the worker renews with
  ``… WHERE status = <processing> AND updated_at = <its stamp>`` and keeps the new stamp. If no
  row matches, someone else reclaimed the job: the lease is lost and the worker stops without
  writing a result.
- **Finish / fail**: the final write happens only while the stamp still matches.
- **Recovery** reclaims with one conditional ``UPDATE … WHERE status = <processing> AND
  updated_at < cutoff RETURNING id``: a job whose worker renewed within the cutoff is never
  taken, and two recoverers cannot both claim one job.

A worker that hangs while still heartbeating keeps its lease; that is why the steps it waits on
(OCR, ffmpeg) carry their own timeouts.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

_log = logging.getLogger("app.worker.lease")
HEARTBEAT_SECONDS = 60.0

Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@dataclass
class Lease:
    """One worker's hold on one row."""

    sessions: Sessions
    model: Any  # a mapped class with ``id``, ``updated_at`` and the status column
    status_column: Any
    processing: Enum
    row_id: uuid.UUID
    stamp: datetime
    lost: bool = field(default=False)

    def gone(self) -> bool:
        """True once the heartbeat found the lease taken (read it at each step of a job)."""
        return self.lost

    def holds(self) -> Any:
        """The SQL condition: the row is still ours."""
        return (
            (self.model.id == self.row_id)
            & (self.status_column == self.processing)
            & (self.model.updated_at == self.stamp)
        )

    async def renew(self) -> bool:
        async with self.sessions() as session, session.begin():
            stamp = await session.scalar(
                update(self.model)
                .where(self.holds())
                .values(updated_at=func.clock_timestamp())
                .returning(self.model.updated_at)
            )
        if stamp is None:
            self.lost = True
            return False
        self.stamp = stamp
        return True


async def claim(
    sessions: Sessions,
    model: Any,
    status_column: Any,
    row_id: uuid.UUID,
    *,
    from_status: Enum,
    to_status: Enum,
) -> Lease | None:
    """Atomically move one row from ``from_status`` to ``to_status``; None if not claimable."""
    async with sessions() as session, session.begin():
        stamp = await session.scalar(
            update(model)
            .where(model.id == row_id, status_column == from_status)
            .values({status_column.key: to_status, "updated_at": func.clock_timestamp()})
            .returning(model.updated_at)
        )
    if stamp is None:
        return None
    return Lease(sessions, model, status_column, to_status, row_id, stamp)


async def reclaim_stuck(
    sessions: Sessions,
    model: Any,
    status_column: Any,
    *,
    processing: Enum,
    back_to: Enum,
    cutoff: datetime,
) -> list[uuid.UUID]:
    """Atomically return every row left ``processing`` with no heartbeat since ``cutoff``."""
    async with sessions() as session, session.begin():
        rows = await session.scalars(
            update(model)
            .where(status_column == processing, model.updated_at < cutoff)
            .values({status_column.key: back_to, "updated_at": func.clock_timestamp()})
            .returning(model.id)
        )
        return list(rows)


@contextlib.asynccontextmanager
async def heartbeat(lease: Lease, every: float | None = None) -> AsyncIterator[Lease]:
    """Renew ``lease`` in the background while the block runs. Leaving the block stops the
    beat between renewals (never in the middle of one), so ``lease.stamp`` is current when the
    caller makes its final, lease-checked write."""
    interval = HEARTBEAT_SECONDS if every is None else every
    stop = asyncio.Event()

    async def beat() -> None:
        while not lease.lost:
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
                return  # asked to stop
            except TimeoutError:
                pass
            try:
                if not await lease.renew():
                    _log.warning("lease_lost")
            except Exception:  # a database blip: try again at the next beat
                _log.warning("lease_renew_failed")

    task = asyncio.create_task(beat())
    try:
        yield lease
    finally:
        stop.set()
        await task
