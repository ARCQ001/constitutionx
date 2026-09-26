"""Gamification JSONB — §11: ``AchievementCriteria``."""

from __future__ import annotations

from typing import Literal

from app.schemas.jsonb.base import JsonbModel


class AchievementCriteria(JsonbModel):
    """``achievement.criteria``."""

    type: Literal["count", "streak", "accuracy", "completion"]
    metric: str
    threshold: int
    scope: str | None
