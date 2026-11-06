"""Progress use cases — §24 (REQ-PRG-002 to REQ-PRG-005), REQ-API-009, REQ-CACHE-006/008.

The service owns the request's transaction and commits once, when the work succeeded.

**Recording an event** (``POST /progress/events``), in order (spec v3.4, ADR 0014):

1. The fingerprint is the whole event, target content included. A cached committed
   result for the key (Redis, non-authoritative) is answered from directly; otherwise
   the durable ``request_idempotency`` row decides: the same payload returns the stored
   original result with nothing applied; another payload is 409
   ``CONFLICT_IDEMPOTENCY_KEY_REUSED``.
2. The content must be served now: a verified, unsuperseded Article, or a verified Learn
   module, read through those modules' own repositories (REQ-MOD-002). Anything else is
   404 ``RESOURCE_NOT_FOUND`` and writes nothing, so the key stays free.
3. The account's totals are locked (``GamificationService.open``), serializing the
   account's writes, and the record is looked up again: a twin that committed while
   this request waited is answered as a repeat. The item is merged forward only
   (REQ-CACHE-008): a delayed ``started`` never undoes ``completed``, and
   ``completed_at`` is the server time of the first completion.
4. A first completion earns the full award; completing something already completed
   earns the reduced repeat award (once per activity per local date, within the rolling
   24-hour cap). ``started`` earns nothing. A replay never reaches this step.
5. Totals, streak and the ``request_idempotency`` row with the result are written, and
   all of it commits together; the result is then cached (best effort).

Order of arrival does not matter: an offline queue may replay its events in any order,
at any age, any number of times, and each key is applied at most once.

**Reading** (``GET /progress``): one page of the caller's own items, optionally of one
content type, latest change first. Identity is the session's; no parameter names a user.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.idempotency import Endpoint, ResultCache, fingerprint, key_reused
from app.core.pagination import PageParams
from app.db.models.enums import ProgressStatus
from app.db.models.identity import RequestIdempotency
from app.domain.gamification.xp_table import Activity
from app.repositories.articles_repo import ArticlesRepository
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.learn_repo import LearnRepository
from app.repositories.progress_repo import ItemState, ProgressRepository
from app.schemas.envelope import PageEnvelope
from app.schemas.progress import (
    STATUS_OF,
    TABLE_OF,
    TERM_OF,
    ContentTerm,
    EventContent,
    ProgressEventRequest,
    ProgressEventResult,
    ProgressItemOut,
)
from app.services.gamification_service import GamificationService, Rewards

_ACTIVITY = {EventContent.ARTICLE: Activity.ARTICLE, EventContent.LEARN_MODULE: Activity.LESSON}
_TERM = {
    EventContent.ARTICLE: ContentTerm.ARTICLE,
    EventContent.LEARN_MODULE: ContentTerm.LEARN_MODULE,
}


@dataclass(frozen=True, slots=True)
class ProgressListQuery:
    """A validated ``GET /progress`` request."""

    page: PageParams
    content_type: ContentTerm | None


@dataclass(frozen=True, slots=True)
class Recorded:
    result: ProgressEventResult
    replayed: bool


def _merged(before: ItemState | None, target: ProgressStatus, now: datetime) -> ItemState:
    """The item after an event: status only moves forward; the first completion stays."""
    if before is None:
        before = ItemState(ProgressStatus.NOT_STARTED, None, None)
    status = max(before.status, target, key=list(ProgressStatus).index)
    completed_at = before.completed_at
    if completed_at is None and status is ProgressStatus.COMPLETED:
        completed_at = now
    return ItemState(status, before.score, completed_at)


def _replayed(stored: RequestIdempotency, payload_fingerprint: str) -> ProgressEventResult:
    """The original result a durable record holds; 409 for another payload."""
    if stored.payload_fingerprint != payload_fingerprint:
        raise key_reused()
    if stored.progress_status is None:
        raise AppError(ErrorCode.INTERNAL_ERROR)  # a progress record always has one
    return ProgressEventResult(
        content_type=TERM_OF[stored.content_type],
        content_id=stored.content_id,
        status=stored.progress_status,
        completed_at=stored.completed_at,
        xp_awarded=stored.xp_awarded,
        xp_total=stored.xp_total,
        streak_days=stored.streak_days,
    )


class ProgressService:
    """Progress events and reads, within one database session and transaction."""

    def __init__(
        self,
        session: AsyncSession,
        repo: ProgressRepository,
        gamification: GamificationService,
        records: IdempotencyRepository,
        cache: ResultCache,
    ) -> None:
        self._session = session
        self._repo = repo
        self._gamification = gamification
        self._records = records
        self._cache = cache
        self._articles = ArticlesRepository(session)
        self._learn = LearnRepository(session)

    async def record(self, user_id: uuid.UUID, key: str, event: ProgressEventRequest) -> Recorded:
        """Apply one event, or answer a repeat of it; see the module docstring."""
        payload_fingerprint = fingerprint(event.model_dump(mode="json"))
        cached = await self._cache.get(Endpoint.PROGRESS_EVENTS, user_id, key)
        if cached is not None:
            if cached.fingerprint != payload_fingerprint:
                raise key_reused()
            return Recorded(ProgressEventResult.model_validate(cached.result), replayed=True)
        stored = await self._records.find(user_id, Endpoint.PROGRESS_EVENTS, key)
        if stored is not None:
            return Recorded(_replayed(stored, payload_fingerprint), replayed=True)
        await self._require_served(event.content_type, event.content_id)
        rewards = await self._gamification.open(user_id)
        stored = await self._records.find(user_id, Endpoint.PROGRESS_EVENTS, key)
        if stored is not None:  # a twin committed while this request waited for the lock
            return Recorded(_replayed(stored, payload_fingerprint), replayed=True)
        result = await self._apply(rewards, event)
        await self._records.insert(
            user_id=user_id,
            endpoint=Endpoint.PROGRESS_EVENTS,
            key=key,
            payload_fingerprint=payload_fingerprint,
            content_type=TABLE_OF[result.content_type],
            content_id=result.content_id,
            progress_status=result.status,
            completed_at=result.completed_at,
            xp_awarded=result.xp_awarded,
            xp_total=result.xp_total,
            streak_days=result.streak_days,
            at=rewards.now,
        )
        await self._session.commit()
        await self._cache.put(
            Endpoint.PROGRESS_EVENTS,
            user_id,
            key,
            payload_fingerprint,
            result.model_dump(mode="json"),
        )
        return Recorded(result, replayed=False)

    async def _require_served(self, content: EventContent, content_id: uuid.UUID) -> None:
        if content is EventContent.ARTICLE:
            found = await self._articles.find(content_id) is not None
        else:
            found = await self._learn.find(content_id) is not None
        if not found:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)

    async def _apply(self, rewards: Rewards, event: ProgressEventRequest) -> ProgressEventResult:
        user_id = rewards.user_id
        table = TABLE_OF[_TERM[event.content_type]]
        before = await self._repo.find_item(user_id, table, event.content_id)
        target = STATUS_OF[event.event_type]
        after = _merged(before, target, rewards.now)
        if after != before:
            after = await self._repo.merge_item(
                user_id, table, event.content_id, after, at=rewards.now
            )
            self._gamification.mark_activity(rewards)
        activity = _ACTIVITY[event.content_type]
        if target is ProgressStatus.COMPLETED:
            if before is None or before.status is not ProgressStatus.COMPLETED:
                await self._gamification.award_first(rewards, activity, event.content_id)
            else:
                await self._gamification.award_repeat(rewards, activity, event.content_id)
        outcome = await self._gamification.close(rewards)
        return ProgressEventResult(
            content_type=_TERM[event.content_type],
            content_id=event.content_id,
            status=after.status,
            completed_at=after.completed_at,
            xp_awarded=outcome.xp_awarded,
            xp_total=outcome.xp_total,
            streak_days=outcome.streak_days,
        )

    async def list_items(
        self, user_id: uuid.UUID, query: ProgressListQuery
    ) -> PageEnvelope[ProgressItemOut]:
        """One bounded page of the caller's items and its §9.4 ``meta``."""
        terms = [query.content_type] if query.content_type else list(ContentTerm)
        tables = [TABLE_OF[term] for term in terms]
        total = await self._repo.count(user_id, tables)
        rows = await self._repo.page(
            user_id, tables, offset=query.page.offset, limit=query.page.limit
        )
        items = [
            ProgressItemOut.of(
                TERM_OF[content_type],
                content_id,
                status or ProgressStatus.NOT_STARTED,
                score,
                completed_at,
                updated_at,
            )
            for content_type, content_id, status, score, completed_at, updated_at in rows
        ]
        return PageEnvelope(data=items, meta=query.page.meta(total))
