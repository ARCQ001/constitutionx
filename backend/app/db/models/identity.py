"""§10.1 — identity, progress, gamification (9 tables), plus ``request_idempotency``
(§9.5, spec v3.4, migration 0008).

Rows owned by a user are deleted with the user (``ON DELETE CASCADE``): §10
annotates ``refresh_token`` and ``device_token`` that way, and REQ-ACC-004 lists
every other table here for purge (ADR 0010, P3-D9). Purge itself is Phase 4.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import (
    CONTENT_TYPE,
    DEVICE_PLATFORM,
    IDEMPOTENCY_ENDPOINT,
    PROGRESS_STATUS,
    USER_STATUS,
    ContentType,
    DevicePlatform,
    IdempotencyEndpoint,
    ProgressStatus,
    UserStatus,
)
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.gamification import AchievementCriteria

_USER_ID = "user.id"


class User(Record, Base):
    __tablename__ = "user"

    email: Mapped[str] = mapped_column(CITEXT(), unique=True)
    password_hash: Mapped[str]
    display_name: Mapped[str | None]
    timezone_offset_minutes: Mapped[int | None] = mapped_column(server_default=text("0"))
    status: Mapped[UserStatus | None] = mapped_column(
        USER_STATUS, server_default=UserStatus.ACTIVE.value
    )
    deletion_requested_at: Mapped[datetime | None]
    purge_after: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]


class RefreshToken(Record, Base):
    __tablename__ = "refresh_token"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    jti: Mapped[uuid.UUID] = mapped_column(unique=True)
    issued_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    replaced_by: Mapped[uuid.UUID | None]
    user_agent_hash: Mapped[str | None]

    __table_args__ = (Index("ix_refresh_token_user_id_expires_at", "user_id", "expires_at"),)


class DeviceToken(Record, Base):
    """Push transport only (§48)."""

    __tablename__ = "device_token"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    token: Mapped[str] = mapped_column(unique=True)
    platform: Mapped[DevicePlatform | None] = mapped_column(DEVICE_PLATFORM)
    last_seen_at: Mapped[datetime | None]


class UserProgress(Record, Base):
    __tablename__ = "user_progress"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(_USER_ID, ondelete="CASCADE"), unique=True
    )
    xp_total: Mapped[int] = mapped_column(server_default=text("0"))
    level: Mapped[int] = mapped_column(server_default=text("1"))
    streak_days: Mapped[int] = mapped_column(server_default=text("0"))
    last_activity_date: Mapped[date | None]

    __table_args__ = (CheckConstraint("xp_total >= 0", name="xp_total_non_negative"),)


class XpEvent(Record, Base):
    """The XP ledger (REQ-XP-003). One award per ``(user_id, idempotency_key)``."""

    __tablename__ = "xp_event"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    event_type: Mapped[str | None]
    activity_id: Mapped[str | None]
    xp_amount: Mapped[int | None]
    idempotency_key: Mapped[str]

    __table_args__ = (
        CheckConstraint("xp_amount > 0", name="xp_amount_positive"),
        UniqueConstraint("user_id", "idempotency_key"),  # REQ-XP-001
    )


class ProgressItem(Record, Base):
    __tablename__ = "progress_item"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    content_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    content_id: Mapped[uuid.UUID]
    status: Mapped[ProgressStatus | None] = mapped_column(PROGRESS_STATUS)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    completed_at: Mapped[datetime | None]

    __table_args__ = (UniqueConstraint("user_id", "content_type", "content_id"),)


class Achievement(Record, Base):
    __tablename__ = "achievement"

    code: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str | None]
    description: Mapped[str | None]
    criteria: Mapped[AchievementCriteria | None] = mapped_column(
        ValidatedJSONB(AchievementCriteria)
    )
    xp_reward: Mapped[int | None]


class UserAchievement(Record, Base):
    __tablename__ = "user_achievement"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    achievement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("achievement.id", ondelete="RESTRICT")
    )
    unlocked_at: Mapped[datetime | None]

    __table_args__ = (UniqueConstraint("user_id", "achievement_id"),)


class Bookmark(Record, Base):
    __tablename__ = "bookmark"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    content_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    content_id: Mapped[uuid.UUID]

    __table_args__ = (UniqueConstraint("user_id", "content_type", "content_id"),)


class RequestIdempotency(Record, Base):
    """§9.5 durable request idempotency (spec v3.4, migration 0008, ADR 0014).

    One row per ``(user_id, endpoint, idempotency_key)``, written in the same
    transaction as the request's effects, holding the payload fingerprint (target
    resource included) and the original business result. Deleted with the account;
    no other expiry (retention pending an approved retry-horizon policy).
    """

    __tablename__ = "request_idempotency"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_USER_ID, ondelete="CASCADE"))
    endpoint: Mapped[IdempotencyEndpoint] = mapped_column(IDEMPOTENCY_ENDPOINT)
    idempotency_key: Mapped[str]
    payload_fingerprint: Mapped[str]
    content_type: Mapped[ContentType] = mapped_column(CONTENT_TYPE)
    content_id: Mapped[uuid.UUID]
    quiz_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quiz_attempt.id", ondelete="CASCADE")
    )
    # The decision a role-play record replays (migration 0009, ADR 0015).
    role_play_step_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("role_play_step.id", ondelete="CASCADE")
    )
    progress_status: Mapped[ProgressStatus | None] = mapped_column(PROGRESS_STATUS)
    completed_at: Mapped[datetime | None]
    xp_awarded: Mapped[int]
    xp_total: Mapped[int]
    streak_days: Mapped[int]

    __table_args__ = (
        UniqueConstraint("user_id", "endpoint", "idempotency_key"),
        CheckConstraint("char_length(idempotency_key) >= 8", name="key_min_length"),
        CheckConstraint("char_length(idempotency_key) <= 128", name="key_max_length"),
        CheckConstraint("char_length(payload_fingerprint) = 64", name="fingerprint_digest"),
        CheckConstraint("xp_awarded >= 0", name="xp_awarded_non_negative"),
        CheckConstraint("xp_total >= 0", name="xp_total_non_negative"),
        CheckConstraint("streak_days >= 0", name="streak_days_non_negative"),
    )


# §10: INDEX (user_id, created_at DESC) — declared after the class so the
# descending column can be expressed.
Index("ix_xp_event_user_id_created_at", XpEvent.user_id, XpEvent.created_at.desc())
