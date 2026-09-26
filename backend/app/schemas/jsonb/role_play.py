"""Role Play JSONB — §11: ``RoleplayState``.

Role Play's own model; it shares nothing with the Scenario Engine (REQ-MOD-003).
``decision_outcome.citations`` uses the shared ``CitationList``.
"""

from __future__ import annotations

from app.schemas.jsonb.base import JsonbModel


class RoleplayState(JsonbModel):
    """``role_play_scenario.initial_state`` and ``decision_node.state``."""

    variables: dict[str, str | int | bool]
    flags: list[str]
    turn: int
