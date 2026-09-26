"""Content JSONB — §11: ``KeyPoints``, ``PowerList``, ``FunctionList``, ``LimitationList``."""

from __future__ import annotations

from app.schemas.jsonb.base import JsonbModel


class KeyPoint(JsonbModel):
    text: str
    citation_chunk_id: str | None


class KeyPoints(JsonbModel):
    """``article.key_points``."""

    points: list[KeyPoint]


class PowerItem(JsonbModel):
    """One item of a power, function or limitation list.

    §11 lists ``citation_chunk_id`` without a type here; it has the ``str|null``
    type §11 gives the same key in ``KeyPoints`` (ADR 0010).
    """

    title: str
    description: str
    article_refs: list[str]
    citation_chunk_id: str | None


class PowerList(JsonbModel):
    """``institution.powers`` and ``role.powers``."""

    items: list[PowerItem]


class FunctionList(JsonbModel):
    """``institution.functions`` — "same shape as ``PowerList``" (§11)."""

    items: list[PowerItem]


class LimitationList(JsonbModel):
    """``institution.limitations`` and ``role.limitations`` — same shape as ``PowerList``."""

    items: list[PowerItem]
