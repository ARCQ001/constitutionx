"""Visual Learning JSONB — §11: ``NodePosition``."""

from __future__ import annotations

from app.schemas.jsonb.base import JsonbModel


class NodePosition(JsonbModel):
    """``visual_node.position``."""

    x: float
    y: float
    layer: int | None
