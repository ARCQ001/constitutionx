"""Scenario Engine endpoints — §9.7, §18 (REQ-SCN-002–009), §17, proposed D7.

Guarded test database (migration 0011 applied there only), Redis database 15, scripted model,
fake vector store. Statuses must come from the Rule Engine; only reviewed content is served;
an emergency saves nothing.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, func, insert, select

from app.ai.retrieval import Match
from app.ai.runtime import AiRuntime
from app.db.models.enums import VerificationStatus
from app.db.models.scenario import Scenario, ScenarioRule, ScenarioRuleStatus, ScenarioSession
from tests.ai_fakes import FakeStore
from tests.ai_teacher.conftest import Ai
from tests.articles.conftest import REVIEWED_AT, auth
from tests.auth.conftest import SignedIn, execute
from tests.unit.test_scenario_graph import (
    A22,
    ARRESTED,
    CITATION,
    EXPLAINED,
    HOURS,
    ScriptedProvider,
    extraction,
)

BASE = "/api/v1/scenarios"
VERIFIED = VerificationStatus.VERIFIED


async def add_scenario(ai: Ai, reviewer: uuid.UUID, *, verified: bool, title: str) -> uuid.UUID:
    review = {"verification_status": VERIFIED, "reviewer_id": reviewer, "reviewed_at": REVIEWED_AT}
    draft = {"verification_status": VerificationStatus.DRAFT}
    rows = await execute(
        ai.database,
        insert(Scenario)
        .values(
            title=title,
            description="Fixture",
            source_id=ai.source_id,
            **(review if verified else draft),
        )
        .returning(Scenario.id),
    )
    scenario_id: uuid.UUID = rows[0]["id"]
    citation = {**CITATION, "source_id": str(ai.source_id)}
    await execute(
        ai.database,
        insert(ScenarioRule).values(
            scenario_id=scenario_id,
            condition={"all": [{"fact": "arrested", "op": "eq", "value": True}], "any": []},
            action="Ask to be produced before the nearest magistrate",
            status=ScenarioRuleStatus.PERMITTED,
            explanation="Article 22(2) requires production within twenty-four hours.",
            citation=citation,
            required_facts={"facts": [{"key": "arrested", "question": "Were you arrested?"}]},
            **(review if verified else draft),
        ),
    )
    return scenario_id


@pytest.fixture
async def scenarios(app: FastAPI, ai: Ai, reader: SignedIn) -> Any:
    provider = ScriptedProvider(extraction(ARRESTED, HOURS), [EXPLAINED])
    store = FakeStore({"constitutionx-authoritative": [Match(A22, 0.9)]})
    app.state.ai_runtime = AiRuntime(provider, store)
    app.state.settings = app.state.settings.model_copy(update={"scenario_ai_enabled": True})
    served = await add_scenario(ai, reader.user_id, verified=True, title="Fixture arrest")
    draft = await add_scenario(ai, reader.user_id, verified=False, title="Fixture draft")
    yield served, draft, provider
    await execute(ai.database, delete(ScenarioSession))
    await execute(ai.database, delete(Scenario))


async def test_only_reviewed_scenarios_with_reviewed_rules_are_served(
    client: AsyncClient, reader: SignedIn, scenarios: Any
) -> None:
    served, draft, _ = scenarios
    listed = (await client.get(BASE, headers=auth(reader))).json()["data"]
    assert [s["id"] for s in listed] == [str(served)]
    assert (await client.get(f"{BASE}/{draft}", headers=auth(reader))).status_code == 404
    detail = (await client.get(f"{BASE}/{served}", headers=auth(reader))).json()["data"]
    assert detail["fact_questions"] == ["Were you arrested?"]


async def test_an_analysis_is_decided_by_the_rule_engine_and_saved(
    client: AsyncClient, reader: SignedIn, ai: Ai, scenarios: Any
) -> None:
    served, draft, _ = scenarios
    situation = "My brother was arrested yesterday and is still held at the police station."

    response = await client.post(
        f"{BASE}/analyze",
        json={"scenario_id": str(served), "situation": situation},
        headers=auth(reader),
    )

    assert response.status_code == 200
    result = response.json()["data"]["result"]
    assert [(o["title"], o["status"]) for o in result["options"]] == [
        ("Ask to be produced before the nearest magistrate", "permitted")
    ]
    assert result["disclaimer"].startswith("Based on the available constitutional sources")
    rows = await execute(ai.database, select(func.count().label("n")).select_from(ScenarioSession))
    assert rows[0]["n"] == 1
    refused = await client.post(
        f"{BASE}/analyze",
        json={"scenario_id": str(draft), "situation": situation},
        headers=auth(reader),
    )
    assert refused.status_code == 404  # a draft is never analysed


async def test_an_emergency_returns_help_and_saves_nothing(
    client: AsyncClient, reader: SignedIn, ai: Ai, scenarios: Any
) -> None:
    served, _, provider = scenarios
    provider.extraction = extraction(ARRESTED, emergency=True)

    response = await client.post(
        f"{BASE}/analyze",
        json={
            "scenario_id": str(served),
            "situation": "Help me now, he is bleeding at the station",
        },
        headers=auth(reader),
    )

    data = response.json()["data"]
    assert data["result"] is None and "112" in data["emergency"]
    rows = await execute(ai.database, select(func.count().label("n")).select_from(ScenarioSession))
    assert rows[0]["n"] == 0


async def test_switched_off_is_an_honest_503(
    app: FastAPI, client: AsyncClient, reader: SignedIn, scenarios: Any
) -> None:
    served, _, provider = scenarios
    app.state.settings = app.state.settings.model_copy(update={"scenario_ai_enabled": False})
    response = await client.post(
        f"{BASE}/analyze",
        json={"scenario_id": str(served), "situation": "I was arrested and not told why at all."},
        headers=auth(reader),
    )
    assert response.status_code == 503
    assert provider.calls == []
    assert (await client.get(BASE, headers=auth(reader))).status_code == 503
    assert (await client.get(f"{BASE}/{served}", headers=auth(reader))).status_code == 503
