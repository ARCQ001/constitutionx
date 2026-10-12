"""Progress request and response models — §24 (REQ-PRG-004, REQ-PRG-005), §25 terms.

**Content-type terms.** The API names content with the §25 terms; the database with the
§10 table names (ADR 0010, C2; ADR 0013 deferred this mapping to this slice):
``article`` ↔ ``article``, ``learn_module`` ↔ ``learning_module``, ``quiz`` ↔ ``quiz``.
No other content is served yet, so no other term is accepted.

**Event** (REQ-PRG-004): ``event_id``, ``event_type``, ``module``, ``content_type``,
``content_id``, ``occurred_at`` and ``properties``. ``user_id`` is *not* accepted:
identity comes from the session alone, so a body naming a user is refused like any other
unknown field. The accepted values:

- ``event_type``: ``started`` (in progress) or ``completed``;
- ``content_type``: ``article`` or ``learn_module``, with ``module`` the module that
  serves it (``articles`` or ``learn``, §4). Quiz progress is recorded only by a graded
  attempt (``POST /quizzes/{id}/attempts``), never asserted by the client;
- ``occurred_at``: an aware ISO-8601 time. It is the client's claim and decides nothing:
  status merges by order of progress, and XP and streaks use the server's clock;
- ``properties``: §24 allow-lists keys but names none, so the only accepted value is
  ``{}`` (REQ-PRG-005: no free text can be sent).

Requests reject unknown fields and keep submitted values out of error text.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.db.models.enums import ContentType, ProgressStatus
from app.schemas.provenance import utc_whole_seconds


class ContentTerm(StrEnum):
    """§25 API terms for content that progress can name."""

    ARTICLE = "article"
    LEARN_MODULE = "learn_module"
    QUIZ = "quiz"


TABLE_OF: dict[ContentTerm, ContentType] = {
    ContentTerm.ARTICLE: ContentType.ARTICLE,
    ContentTerm.LEARN_MODULE: ContentType.LEARNING_MODULE,
    ContentTerm.QUIZ: ContentType.QUIZ,
}
TERM_OF: dict[ContentType, ContentTerm] = {table: term for term, table in TABLE_OF.items()}


class EventContent(StrEnum):
    """What a client may report progress on: content it reads, not content it is graded on."""

    ARTICLE = "article"
    LEARN_MODULE = "learn_module"


class ProgressModule(StrEnum):
    """The §4 module that serves an event's content."""

    ARTICLES = "articles"
    LEARN = "learn"


MODULE_OF: dict[EventContent, ProgressModule] = {
    EventContent.ARTICLE: ProgressModule.ARTICLES,
    EventContent.LEARN_MODULE: ProgressModule.LEARN,
}


class ProgressEventType(StrEnum):
    STARTED = "started"
    COMPLETED = "completed"


STATUS_OF: dict[ProgressEventType, ProgressStatus] = {
    ProgressEventType.STARTED: ProgressStatus.IN_PROGRESS,
    ProgressEventType.COMPLETED: ProgressStatus.COMPLETED,
}


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class EventProperties(_Request):
    """REQ-PRG-005 allow-list: no key is allowed until the specification names one."""


class ProgressEventRequest(_Request):
    """``POST /progress/events``: one event (REQ-PRG-004), without ``user_id``."""

    event_id: uuid.UUID
    event_type: ProgressEventType
    module: ProgressModule
    content_type: EventContent
    content_id: uuid.UUID
    occurred_at: AwareDatetime
    properties: EventProperties = Field(default_factory=EventProperties)

    @model_validator(mode="after")
    def _module_serves_content(self) -> Self:
        if MODULE_OF[self.content_type] is not self.module:
            raise ValueError("module must be the module that serves content_type")
        return self


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProgressEventResult(_Response):
    """The item's state after the event, and what the event earned."""

    content_type: ContentTerm
    content_id: uuid.UUID
    status: ProgressStatus
    completed_at: AwareDatetime | None
    xp_awarded: int
    xp_total: int
    streak_days: int

    @field_serializer("completed_at")
    def _completed_at(self, value: datetime | None) -> str | None:
        return None if value is None else utc_whole_seconds(value)


class ProgressItemOut(_Response):
    """``GET /progress`` item. ``score`` is a percentage for quizzes, null otherwise."""

    content_type: ContentTerm
    content_id: uuid.UUID
    status: ProgressStatus
    score: float | None
    completed_at: AwareDatetime | None
    updated_at: AwareDatetime

    @classmethod
    def of(
        cls,
        term: ContentTerm,
        content_id: uuid.UUID,
        status: ProgressStatus,
        score: Decimal | None,
        completed_at: datetime | None,
        updated_at: datetime,
    ) -> ProgressItemOut:
        return cls(
            content_type=term,
            content_id=content_id,
            status=status,
            score=None if score is None else float(score),
            completed_at=completed_at,
            updated_at=updated_at,
        )

    @field_serializer("completed_at")
    def _completed_at(self, value: datetime | None) -> str | None:
        return None if value is None else utc_whole_seconds(value)

    @field_serializer("updated_at")
    def _updated_at(self, value: datetime) -> str:
        return utc_whole_seconds(value)


class GamificationSummary(_Response):
    """``GET /gamification/summary``: the ledger total and the streak as shown today.

    ``level`` is not returned: the specification gives it no formula (§10.1 only stores
    it), so any value would be invented.
    """

    xp_total: int
    streak_days: int
    last_activity_date: str | None
