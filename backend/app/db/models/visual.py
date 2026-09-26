"""§10.3 — Visual Learning diagrams (3 tables).

Nodes and edges belong to their module and go with it (``ON DELETE CASCADE``,
as §10 annotates); an edge also goes with either of its nodes. Every node
carries a non-null text alternative (REQ-A11Y-004); CI stage 12 also rejects a
blank one.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import (
    CONTENT_TYPE,
    VERIFICATION_STATUS,
    VISUAL_MODULE_TYPE,
    ContentType,
    VerificationStatus,
    VisualModuleType,
)
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.visual import NodePosition

_MODULE_ID = "visual_module.id"
_NODE_ID = "visual_node.id"


class VisualModule(Record, Base):
    __tablename__ = "visual_module"

    title: Mapped[str | None]
    description: Mapped[str | None]
    type: Mapped[VisualModuleType | None] = mapped_column(VISUAL_MODULE_TYPE)
    topic: Mapped[str | None]
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )
    version: Mapped[str | None]
    verification_status: Mapped[VerificationStatus] = mapped_column(VERIFICATION_STATUS)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]


class VisualNode(Record, Base):
    __tablename__ = "visual_node"

    visual_module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_MODULE_ID, ondelete="CASCADE"))
    title: Mapped[str | None]
    description: Mapped[str | None]
    node_type: Mapped[str | None]
    position: Mapped[NodePosition | None] = mapped_column(ValidatedJSONB(NodePosition))
    text_alternative: Mapped[str]
    related_content_type: Mapped[ContentType | None] = mapped_column(CONTENT_TYPE)
    related_content_id: Mapped[uuid.UUID | None]
    order_index: Mapped[int | None]


class VisualEdge(Record, Base):
    __tablename__ = "visual_edge"

    visual_module_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_MODULE_ID, ondelete="CASCADE"))
    source_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_NODE_ID, ondelete="CASCADE"))
    target_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_NODE_ID, ondelete="CASCADE"))
    relation_type: Mapped[str]
    label: Mapped[str | None]

    __table_args__ = (CheckConstraint("source_node_id <> target_node_id", name="distinct_nodes"),)
