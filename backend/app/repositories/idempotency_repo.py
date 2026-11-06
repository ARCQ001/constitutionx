"""Durable request idempotency data access — §9.5, spec v3.4 (``request_idempotency``).

Database access only. A record is written by ``insert`` in the same transaction as the
request's effects and is read by ``find``. Callers hold the account's totals lock
(``gamification_repo.lock_totals``) when they look again before writing, so two
requests with one key are serialized; ``UNIQUE (user_id, endpoint, idempotency_key)`` is
the final guarantee: a second insert fails and rolls its whole transaction back.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import ContentType, IdempotencyEndpoint, ProgressStatus
from app.db.models.identity import RequestIdempotency


class IdempotencyRepository:
    """``request_idempotency`` queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find(
        self, user_id: uuid.UUID, endpoint: IdempotencyEndpoint, key: str
    ) -> RequestIdempotency | None:
        statement = select(RequestIdempotency).where(
            RequestIdempotency.user_id == user_id,
            RequestIdempotency.endpoint == endpoint,
            RequestIdempotency.idempotency_key == key,
        )
        record: RequestIdempotency | None = await self._session.scalar(statement)
        return record

    async def insert(
        self,
        *,
        user_id: uuid.UUID,
        endpoint: IdempotencyEndpoint,
        key: str,
        payload_fingerprint: str,
        content_type: ContentType,
        content_id: uuid.UUID,
        xp_awarded: int,
        xp_total: int,
        streak_days: int,
        at: datetime,
        quiz_attempt_id: uuid.UUID | None = None,
        role_play_step_id: uuid.UUID | None = None,
        progress_status: ProgressStatus | None = None,
        completed_at: datetime | None = None,
    ) -> None:
        await self._session.execute(
            insert(RequestIdempotency).values(
                user_id=user_id,
                endpoint=endpoint,
                idempotency_key=key,
                payload_fingerprint=payload_fingerprint,
                content_type=content_type,
                content_id=content_id,
                quiz_attempt_id=quiz_attempt_id,
                role_play_step_id=role_play_step_id,
                progress_status=progress_status,
                completed_at=completed_at,
                xp_awarded=xp_awarded,
                xp_total=xp_total,
                streak_days=streak_days,
                created_at=at,
                updated_at=at,
            )
        )
