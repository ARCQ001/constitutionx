"""§10.6 — Role Play (7 tables).

Role Play's own tables and enums; nothing is shared with the Scenario Engine
(REQ-MOD-003). A role's scenarios, a scenario's nodes, a node's options and an
option's outcome form one tree and are deleted together (``CASCADE``).

``decision_outcome.next_node_id`` points at a node of the same tree. It is an
explicit ``ON DELETE NO ACTION``: a node another outcome still leads to cannot
be deleted (P3-D9). PostgreSQL runs cascades as nested trigger queries, so a
single ``DELETE`` of a whole tree is refused too while an outcome links two of
its nodes; the links are cleared first (ADR 0010). REQ-RP-001 (same scenario)
is checked by CI stage 12.

``role_play_step.status`` is ``TEXT NULL``: §10 gives it no type and the
specification does not tie it to ``decision_outcome.status`` (ADR 0010, C5 /
A2).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.db.models.enums import VERIFICATION_STATUS, VerificationStatus, pg_enum
from app.db.types import ValidatedJSONB
from app.schemas.jsonb.citation import CitationList
from app.schemas.jsonb.content import LimitationList, PowerList
from app.schemas.jsonb.role_play import RoleplayState


class DecisionOutcomeStatus(StrEnum):
    PERMITTED = "permitted"
    PROHIBITED = "prohibited"
    CONDITIONAL = "conditional"


class RolePlaySessionStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


DECISION_OUTCOME_STATUS = pg_enum(DecisionOutcomeStatus, "decision_outcome_status")
ROLE_PLAY_SESSION_STATUS = pg_enum(RolePlaySessionStatus, "role_play_session_status")

_SCENARIO_ID = "role_play_scenario.id"
_NODE_ID = "decision_node.id"


class Role(Record, Base):
    __tablename__ = "role"

    name: Mapped[str] = mapped_column(unique=True)
    description: Mapped[str | None]
    constitutional_basis: Mapped[str | None]
    powers: Mapped[PowerList | None] = mapped_column(ValidatedJSONB(PowerList))
    limitations: Mapped[LimitationList | None] = mapped_column(ValidatedJSONB(LimitationList))
    # Review (migration 0009, ADR 0015): only a verified role's scenarios are served.
    verification_status: Mapped[VerificationStatus] = mapped_column(
        VERIFICATION_STATUS, server_default=text("'draft'::verification_status")
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("content_source.id", ondelete="RESTRICT")
    )


class RolePlayScenario(Record, Base):
    __tablename__ = "role_play_scenario"

    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("role.id", ondelete="CASCADE"))
    title: Mapped[str | None]
    description: Mapped[str | None]
    initial_state: Mapped[RoleplayState | None] = mapped_column(ValidatedJSONB(RoleplayState))
    # Review and versioning (migration 0009, ADR 0015): only verified scenarios are served;
    # a correction is a new version (``supersedes_id``), never an edit of reviewed rows.
    verification_status: Mapped[VerificationStatus] = mapped_column(
        VERIFICATION_STATUS, server_default=text("'draft'::verification_status")
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None]
    version: Mapped[str] = mapped_column(server_default=text("'1'"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SCENARIO_ID, ondelete="RESTRICT")
    )

    __table_args__ = (UniqueConstraint("role_id", "title", "version"),)


class DecisionNode(Record, Base):
    __tablename__ = "decision_node"

    scenario_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_SCENARIO_ID, ondelete="CASCADE"))
    state: Mapped[RoleplayState | None] = mapped_column(ValidatedJSONB(RoleplayState))
    situation: Mapped[str | None]
    is_terminal: Mapped[bool | None] = mapped_column(server_default=false())


class DecisionOption(Record, Base):
    __tablename__ = "decision_option"

    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(_NODE_ID, ondelete="CASCADE"))
    title: Mapped[str | None]
    action: Mapped[str | None]
    order_index: Mapped[int | None]


class DecisionOutcome(Record, Base):
    __tablename__ = "decision_outcome"

    option_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("decision_option.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[DecisionOutcomeStatus | None] = mapped_column(DECISION_OUTCOME_STATUS)
    explanation: Mapped[str]
    consequence: Mapped[str]
    next_node_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_NODE_ID, ondelete="NO ACTION")
    )
    score_delta: Mapped[int] = mapped_column(server_default=text("0"))
    citations: Mapped[CitationList] = mapped_column(ValidatedJSONB(CitationList))


class RolePlaySession(Record, Base):
    __tablename__ = "role_play_session"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"))
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_SCENARIO_ID, ondelete="RESTRICT")
    )
    current_node_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(_NODE_ID, ondelete="RESTRICT")
    )
    status: Mapped[RolePlaySessionStatus | None] = mapped_column(ROLE_PLAY_SESSION_STATUS)
    session_score: Mapped[int] = mapped_column(server_default=text("0"))
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]


class RolePlayStep(Record, Base):
    __tablename__ = "role_play_step"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_play_session.id", ondelete="CASCADE")
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(_NODE_ID, ondelete="RESTRICT"))
    option_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("decision_option.id", ondelete="RESTRICT")
    )
    status: Mapped[str | None]  # TEXT NULL — ADR 0010, A2 / C5
    score_delta: Mapped[int | None]
    # What the step showed, kept with it (migration 0009, ADR 0015): history stays
    # readable whatever later happens to the content.
    explanation_snapshot: Mapped[str | None]
    consequence_snapshot: Mapped[str | None]
    citations_snapshot: Mapped[CitationList | None] = mapped_column(ValidatedJSONB(CitationList))
    rubric_version: Mapped[str | None]

    __table_args__ = (Index("ix_role_play_step_session_id_created_at", "session_id", "created_at"),)
