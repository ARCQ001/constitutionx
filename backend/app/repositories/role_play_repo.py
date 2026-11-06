"""Role Play data access — §10.6, §19, ADR 0015. Database access only.

**Serving (ADR 0015).** A scenario is served when it is ``verified`` and its role is
``verified``. A draft, rejected or superseded scenario is invisible to lists and to new
sessions, exactly like an absent one.

**Sessions.** Every session read is scoped to its owner (``user_id``): another account's
session is never returned. A decision locks its session row ``FOR UPDATE`` so two
decisions on one session are serialized; the step, the session update and the XP happen in
the caller's transaction.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import VerificationStatus
from app.db.models.role_play import (
    DecisionNode,
    DecisionOption,
    DecisionOutcome,
    Role,
    RolePlayScenario,
    RolePlaySession,
    RolePlaySessionStatus,
    RolePlayStep,
)


def _served() -> ColumnElement[bool]:
    return (RolePlayScenario.verification_status == VerificationStatus.VERIFIED) & (
        Role.verification_status == VerificationStatus.VERIFIED
    )


class RolePlayRepository:
    """Role Play queries, inside the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------ content

    async def served_roles(self) -> Sequence[Role]:
        statement = (
            select(Role)
            .where(Role.verification_status == VerificationStatus.VERIFIED)
            .order_by(Role.name)
        )
        return (await self._session.scalars(statement)).all()

    async def served_scenarios(self) -> Sequence[tuple[RolePlayScenario, Role]]:
        statement = (
            select(RolePlayScenario, Role)
            .join(Role, Role.id == RolePlayScenario.role_id)
            .where(_served())
            .order_by(Role.name, RolePlayScenario.title)
        )
        return [(scenario, role) for scenario, role in (await self._session.execute(statement))]

    async def scenario(
        self, scenario_id: uuid.UUID, *, served_only: bool
    ) -> tuple[RolePlayScenario, Role] | None:
        statement = (
            select(RolePlayScenario, Role)
            .join(Role, Role.id == RolePlayScenario.role_id)
            .where(RolePlayScenario.id == scenario_id)
        )
        if served_only:
            statement = statement.where(_served())
        row = (await self._session.execute(statement)).one_or_none()
        return None if row is None else (row[0], row[1])

    async def root_scenario_id(self, scenario_id: uuid.UUID) -> uuid.UUID:
        """The first version of a scenario: its ``supersedes_id`` chain followed to the end."""
        current, seen = scenario_id, {scenario_id}
        while True:
            parent = await self._session.scalar(
                select(RolePlayScenario.supersedes_id).where(RolePlayScenario.id == current)
            )
            if parent is None or parent in seen:
                return current
            seen.add(parent)
            current = parent

    async def start_node(self, scenario_id: uuid.UUID) -> DecisionNode | None:
        """The scenario's entry: its one non-terminal node that no outcome leads to."""
        targets = (
            select(DecisionOutcome.next_node_id)
            .join(DecisionOption, DecisionOption.id == DecisionOutcome.option_id)
            .join(DecisionNode, DecisionNode.id == DecisionOption.node_id)
            .where(
                DecisionNode.scenario_id == scenario_id,
                DecisionOutcome.next_node_id.is_not(None),
            )
        )
        statement = select(DecisionNode).where(
            DecisionNode.scenario_id == scenario_id,
            DecisionNode.id.not_in(targets),
            DecisionNode.is_terminal.is_not(True),
        )
        nodes = (await self._session.scalars(statement)).all()
        return nodes[0] if len(nodes) == 1 else None

    async def node(self, node_id: uuid.UUID) -> DecisionNode | None:
        return await self._session.get(DecisionNode, node_id)

    async def options(self, node_id: uuid.UUID) -> Sequence[DecisionOption]:
        statement = (
            select(DecisionOption)
            .where(DecisionOption.node_id == node_id)
            .order_by(DecisionOption.order_index, DecisionOption.id)
        )
        return (await self._session.scalars(statement)).all()

    async def option(self, option_id: uuid.UUID) -> DecisionOption | None:
        return await self._session.get(DecisionOption, option_id)

    async def outcome(self, option_id: uuid.UUID) -> DecisionOutcome | None:
        found: DecisionOutcome | None = await self._session.scalar(
            select(DecisionOutcome).where(DecisionOutcome.option_id == option_id)
        )
        return found

    # ------------------------------------------------------------------ sessions

    async def session(
        self, user_id: uuid.UUID, session_id: uuid.UUID, *, lock: bool = False
    ) -> RolePlaySession | None:
        statement = select(RolePlaySession).where(
            RolePlaySession.id == session_id, RolePlaySession.user_id == user_id
        )
        if lock:
            statement = statement.with_for_update()
        found: RolePlaySession | None = await self._session.scalar(statement)
        return found

    async def active_session(
        self, user_id: uuid.UUID, scenario_id: uuid.UUID
    ) -> RolePlaySession | None:
        statement = (
            select(RolePlaySession)
            .where(
                RolePlaySession.user_id == user_id,
                RolePlaySession.scenario_id == scenario_id,
                RolePlaySession.status == RolePlaySessionStatus.ACTIVE,
            )
            .order_by(RolePlaySession.started_at.desc())
            .limit(1)
        )
        found: RolePlaySession | None = await self._session.scalar(statement)
        return found

    async def add_session(
        self, user_id: uuid.UUID, scenario_id: uuid.UUID, node_id: uuid.UUID, at: datetime
    ) -> RolePlaySession:
        row = RolePlaySession(
            user_id=user_id,
            scenario_id=scenario_id,
            current_node_id=node_id,
            status=RolePlaySessionStatus.ACTIVE,
            session_score=0,
            started_at=at,
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def steps(self, session_id: uuid.UUID) -> Sequence[RolePlayStep]:
        statement = (
            select(RolePlayStep)
            .where(RolePlayStep.session_id == session_id)
            .order_by(RolePlayStep.created_at, RolePlayStep.id)
        )
        return (await self._session.scalars(statement)).all()

    async def step(self, step_id: uuid.UUID) -> RolePlayStep | None:
        return await self._session.get(RolePlayStep, step_id)

    async def step_count(self, session_id: uuid.UUID) -> int:
        """Predefined-option steps only: written decisions (ADR 0018) never use up the
        scenario's step budget."""
        count = await self._session.scalar(
            select(func.count())
            .select_from(RolePlayStep)
            .where(RolePlayStep.session_id == session_id, RolePlayStep.option_id.is_not(None))
        )
        return int(count or 0)

    async def add_step(self, step: RolePlayStep) -> RolePlayStep:
        self._session.add(step)
        await self._session.flush()
        return step

    async def option_titles(self, option_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str | None]:
        if not option_ids:
            return {}
        rows = await self._session.execute(
            select(DecisionOption.id, DecisionOption.title).where(DecisionOption.id.in_(option_ids))
        )
        return {row[0]: row[1] for row in rows}
