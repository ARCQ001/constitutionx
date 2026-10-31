"""Role Play written decisions — ADR 0018 (``POST /role-play/sessions/{id}/custom-decisions``).

Guarded test database, Redis database 15, scripted model, fake vector store. The Role Play
tree is a synthetic fixture; the assessing rules are the committed **draft** Prime Minister
rule set, written straight in as ``verified`` fixture rows (no review is recorded or implied).
Proves: off by default; ownership; per-clause results with a coherent overall verdict; no
node advance; retry without duplicate step, analysis, score or XP; resume and summary.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, update

from app.ai.graphs.scenario import ExtractedFact, Extraction
from app.ai.runtime import AiRuntime
from app.db.models.content import ContentRelation
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from app.db.models.identity import XpEvent
from app.db.models.role_play import (
    DecisionNode,
    DecisionOutcome,
    Role,
    RolePlaySession,
    RolePlayStep,
)
from app.db.models.scenario import Scenario, ScenarioRule, ScenarioSession
from tests.ai_fakes import FakeStore
from tests.ai_teacher.conftest import Ai
from tests.articles.conftest import REVIEWED_AT, auth
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.role_play.conftest import SESSIONS, RolePlay, Tree, key
from tests.unit.test_scenario_graph import ScriptedProvider

DOCS = Path(__file__).resolve().parents[3] / "docs" / "content-review"
TEXT = (
    "I will ask the President to appoint Ravi Mehta, a member of the House of the People who is "
    "not disqualified, which takes the Council of Ministers to 90 Ministers including me."
)


def extraction(*facts: tuple[str, Any, str]) -> Extraction:
    return Extraction(
        situation_summary="A Prime Minister's decision.",
        facts=[
            ExtractedFact(key=k, value=v, state="provided", evidence_span=words)
            for k, v, words in facts
        ],
        issues=[],
        emergency=False,
    )


REGRESSION = extraction(
    ("appoints_minister", True, "appoint Ravi Mehta"),
    ("appointment_through_president", True, "ask the President to appoint"),
    ("appointee_member_of_parliament", True, "a member of the House of the People"),
    ("appointee_disqualified_tenth_schedule", False, "not disqualified"),
    ("total_ministers_after", 90, "90 Ministers including me"),
)


async def _clear(database: SecretStr) -> None:
    await execute(database, delete(RolePlaySession))
    await execute(database, update(DecisionOutcome).values(next_node_id=None))
    await execute(database, delete(Role))
    await execute(database, delete(ScenarioSession))
    await execute(database, delete(ContentRelation))
    await execute(database, delete(Scenario))


async def _rules(database: SecretStr, source_id: uuid.UUID, reviewer: uuid.UUID) -> uuid.UUID:
    from scripts.part_v.artifact import combined_corpus
    from scripts.role_play.store import Source
    from scripts.scenario.candidates import read_candidates
    from scripts.scenario.store import _rule_values, _scenario_values

    pm = read_candidates(combined_corpus(), DOCS / "scenario_pm_candidates.json").scenarios[0]
    source = Source(source_id, "Fixture document", "Fixture authority", "fixture", date(2026, 5, 1))
    review = {
        "verification_status": VerificationStatus.VERIFIED,
        "reviewer_id": reviewer,
        "reviewed_at": REVIEWED_AT,
    }
    rows = await execute(
        database,
        insert(Scenario)
        .values(**_scenario_values(pm.scenario, source), **review)
        .returning(Scenario.id),
    )
    scenario_id: uuid.UUID = rows[0]["id"]
    for rule in pm.scenario.rules:
        values = _rule_values(pm.scenario, rule, source)
        await execute(
            database,
            insert(ScenarioRule).values(
                scenario_id=scenario_id,
                **{k: v for k, v in values.items()},
                **review,
            ),
        )
    return scenario_id


@pytest.fixture
async def written(
    app: FastAPI, ai: Ai, reader: SignedIn
) -> AsyncIterator[tuple[Tree, RolePlay, list[ScriptedProvider]]]:
    await _clear(ai.database)
    role_play = RolePlay(ai.database, ai.source_id, reader.user_id)
    tree = await role_play.tree(await role_play.role())
    await execute(
        ai.database,
        update(DecisionNode)
        .where(DecisionNode.id == tree.start)
        .values(state={"variables": {"house_members": 540}, "flags": [], "turn": 0}),
    )
    scenario_id = await _rules(ai.database, ai.source_id, reader.user_id)
    await execute(
        ai.database,
        insert(ContentRelation).values(
            from_type=ContentType.SCENARIO,
            from_id=scenario_id,
            to_type=ContentType.ROLE_PLAY_SCENARIO,
            to_id=tree.scenario_id,
            relation_type=RelationType.APPLIES_TO,
        ),
    )
    providers = [ScriptedProvider(REGRESSION)]
    app.state.ai_runtime = AiRuntime(providers[0], FakeStore({}))
    app.state.settings = app.state.settings.model_copy(
        update={"scenario_ai_enabled": True, "role_play_custom_decisions_enabled": True}
    )
    yield tree, role_play, providers
    await _clear(ai.database)


async def start(client: AsyncClient, user: SignedIn, tree: Tree) -> dict[str, Any]:
    response = await client.post(
        SESSIONS, json={"scenario_id": str(tree.scenario_id)}, headers=auth(user)
    )
    assert response.status_code in (200, 201), response.text
    data: dict[str, Any] = response.json()["data"]
    return data


async def write(
    client: AsyncClient, user: SignedIn, session_id: str, text: str, headers: dict[str, str]
) -> Any:
    return await client.post(
        f"{SESSIONS}/{session_id}/custom-decisions",
        json={"text": text},
        headers={**auth(user), **headers},
    )


async def count(database: SecretStr, model: Any) -> int:
    rows = await execute(database, select(func.count()).select_from(model))
    return int(next(iter(rows[0].values())))


async def test_off_by_default_the_endpoint_refuses_and_nothing_is_offered(
    app: FastAPI, client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, _ = written
    app.state.settings = app.state.settings.model_copy(
        update={"role_play_custom_decisions_enabled": False}
    )
    session = await start(client, reader, tree)
    assert session["custom_decisions"] is False
    response = await write(client, reader, session["id"], TEXT, key())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_ASSESSMENT_NOT_AVAILABLE"


async def test_a_written_decision_is_assessed_per_clause_and_never_advances(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, _ = written
    session = await start(client, reader, tree)
    assert session["custom_decisions"] is True

    response = await write(client, reader, session["id"], TEXT, key())

    assert response.status_code == 201, response.text
    body = response.json()
    data = body["data"]
    assessment = data["assessment"]
    clauses = {(c["clause"], c["result"]) for c in assessment["clauses"]}
    assert ("Article 75(1)", "allowed") in clauses  # the procedural pass is shown …
    assert ("Article 75(1A)", "not_allowed") in clauses  # … and never hides the prohibition
    assert assessment["verdict"] == "not_allowed"
    assert assessment["situation_facts"][0]["key"] == "house_members"  # set by the situation
    assert data["session"]["current_node"]["id"] == str(tree.start)  # not advanced
    assert data["session"]["session_score"] == -1 and data["xp_awarded"] == 0
    assert data["step"]["kind"] == "written" and data["step"]["status"] is None
    assert body["meta"] == {"replayed": False}


async def test_a_retry_returns_the_recorded_result_and_duplicates_nothing(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, providers = written
    session = await start(client, reader, tree)
    headers = key()
    first = await write(client, reader, session["id"], TEXT, headers)
    steps, analyses = (
        await count(ai.database, RolePlayStep),
        await count(ai.database, ScenarioSession),
    )
    calls = len(providers[0].calls)

    again = await write(client, reader, session["id"], TEXT, headers)

    assert again.status_code == 200 and again.json()["meta"] == {"replayed": True}
    assert again.json()["data"]["assessment"] == first.json()["data"]["assessment"]
    assert again.json()["data"]["session"]["session_score"] == -1
    assert await count(ai.database, RolePlayStep) == steps
    assert await count(ai.database, ScenarioSession) == analyses
    assert len(providers[0].calls) == calls  # the repeat costs no model call
    assert await count(ai.database, XpEvent) == 0


async def test_a_key_reused_for_other_text_or_an_option_is_refused(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, _ = written
    session = await start(client, reader, tree)
    headers = key()
    await write(client, reader, session["id"], TEXT, headers)
    other = await write(client, reader, session["id"], "Something else entirely.", headers)
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    option = await client.post(
        f"{SESSIONS}/{session['id']}/decisions",
        json={"option_id": str(tree.lawful)},
        headers={**auth(reader), **headers},
    )
    assert option.status_code == 409


async def test_clarification_is_never_scored_and_says_what_to_do_next(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, providers = written
    providers[0].extraction = extraction(("appoints_minister", True, "appoint Ravi Mehta"))
    session = await start(client, reader, tree)
    response = await write(client, reader, session["id"], TEXT, key())
    data = response.json()["data"]
    assert data["assessment"]["verdict"] == "cannot_determine"
    assert data["assessment"]["next_action"] == "answer_questions"
    assert data["assessment"]["score_delta"] == 0 and data["session"]["session_score"] == 0


async def test_another_account_s_session_is_not_found(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, _ = written
    session = await start(client, reader, tree)
    other = await sign_in(client, ai.database, "other-written@example.test")
    response = await write(client, other, session["id"], TEXT, key())
    assert response.status_code == 404


async def test_history_resume_and_the_final_summary(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, _ = written
    session = await start(client, reader, tree)
    await write(client, reader, session["id"], TEXT, key())
    resumed = (await client.get(f"{SESSIONS}/{session['id']}", headers=auth(reader))).json()
    written_steps = [s for s in resumed["data"]["steps"] if s["kind"] == "written"]
    assert len(written_steps) == 1 and written_steps[0]["assessment"]["verdict"] == "not_allowed"

    for option in (tree.lawful, tree.closing):
        done = await client.post(
            f"{SESSIONS}/{session['id']}/decisions",
            json={"option_id": str(option)},
            headers={**auth(reader), **key()},
        )
        assert done.status_code == 201, done.text
    final = done.json()["data"]["session"]
    assert final["status"] == "completed" and final["custom_decisions"] is False
    summary = final["summary"]
    assert summary["written_by_verdict"] == {"not_allowed": 1}
    assert summary["options_by_status"] == {"permitted": 2}
    assert summary["educational_points"] == -1 + 5 + 4
    completed = await write(client, reader, session["id"], TEXT, key())
    assert completed.status_code == 409  # a finished session takes no written decision


async def test_an_emergency_leads_with_help_and_records_nothing(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    tree, _, providers = written
    providers[0].extraction = Extraction(
        situation_summary="Danger.", facts=[], issues=[], emergency=True
    )
    session = await start(client, reader, tree)
    response = await write(client, reader, session["id"], "Someone is in danger now.", key())
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["assessment"] is None and data["emergency"]
    assert await count(ai.database, RolePlayStep) == 0
    assert await count(ai.database, ScenarioSession) == 0


async def test_a_decision_dependent_size_is_calculated_through_the_service(
    client: AsyncClient, ai: Ai, reader: SignedIn, written: Any
) -> None:
    """The node's stored derivation (60 + the Ministers added) runs end to end."""
    import json

    tree, _, providers = written
    derive = {
        "key": "total_ministers_after",
        "sum_of": ["current_ministers", "ministers_added"],
        "inputs": [{"key": "ministers_added", "question": "How many people would it add?"}],
        "unless": [],
        "unless_reason": None,
    }
    await execute(
        ai.database,
        update(DecisionNode)
        .where(DecisionNode.id == tree.start)
        .values(
            state={
                "variables": {"house_members": 540, "current_ministers": 60},
                "flags": ["derive:" + json.dumps(derive, sort_keys=True)],
                "turn": 0,
            }
        ),
    )
    providers[0].extraction = extraction(("ministers_added", 30, "30 more Ministers"))
    session = await start(client, reader, tree)

    response = await write(
        client, reader, session["id"], "I will appoint 30 more Ministers.", key()
    )

    assessment = response.json()["data"]["assessment"]
    calculated = [f for f in assessment["situation_facts"] if f["key"] == "total_ministers_after"]
    assert calculated and calculated[0]["value"] == 90
    assert calculated[0]["statement"].startswith("Calculated: 60 (set by the situation)")
    assert assessment["verdict"] == "not_allowed"
