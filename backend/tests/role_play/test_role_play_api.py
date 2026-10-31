"""Role Play endpoints — §19 (REQ-RP-003 to 015), §9.5, §23, ADR 0015 (D1, D2).

Synthetic content only (see ``conftest``). Every test starts and ends with no Role Play rows.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import func, select

from app.db.models.identity import XpEvent
from app.db.models.role_play import RolePlayStep
from app.domain.gamification.xp_table import FIRST_AWARD, Activity
from tests.articles.conftest import auth
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.role_play.conftest import ROLES, SCENARIOS, SESSIONS, RolePlay, Tree, key

XP = FIRST_AWARD[Activity.ROLE_PLAY]


async def start(client: AsyncClient, user: SignedIn, scenario_id: uuid.UUID) -> Response:
    return await client.post(SESSIONS, json={"scenario_id": str(scenario_id)}, headers=auth(user))


async def choose(
    client: AsyncClient,
    user: SignedIn,
    session_id: str,
    option_id: uuid.UUID,
    headers: dict[str, str] | None = None,
) -> Response:
    return await client.post(
        f"{SESSIONS}/{session_id}/decisions",
        json={"option_id": str(option_id)},
        headers={**auth(user), **(headers or key())},
    )


async def ready(role_play: RolePlay) -> Tree:
    return await role_play.tree(await role_play.role())


async def xp_rows(role_play: RolePlay, user_id: uuid.UUID) -> list[dict[str, Any]]:
    return await execute(
        role_play.database, select(XpEvent.__table__).where(XpEvent.user_id == user_id)
    )


# ------------------------------------------------------------------ serving


async def test_only_verified_scenarios_of_verified_roles_are_served(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    served = await ready(role_play)
    await role_play.tree(
        await role_play.role("Fixture role b"), title="Fixture draft", verified=False
    )
    await role_play.tree(await role_play.role("Fixture draft role", verified=False))

    listed = (await client.get(SCENARIOS, headers=auth(reader))).json()["data"]
    roles = (await client.get(ROLES, headers=auth(reader))).json()["data"]

    assert [s["id"] for s in listed] == [str(served.scenario_id)]
    assert [r["name"] for r in roles] == ["Fixture role", "Fixture role b"]  # both verified
    hidden = await role_play.tree(await role_play.role("Fixture hidden role"), verified=False)
    assert (await start(client, reader, hidden.scenario_id)).status_code == 404


# ------------------------------------------------------------------ a whole session


async def test_a_session_runs_to_completion_with_xp_once_and_a_reconciled_score(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)

    opened = await start(client, reader, tree.scenario_id)
    assert opened.status_code == 201
    session = opened.json()["data"]
    assert session["current_node"]["id"] == str(tree.start)
    assert {o["title"] for o in session["current_node"]["options"]} == {
        "Fixture lawful option",
        "Fixture unlawful option",
    }
    assert "outcome" not in str(session["current_node"])  # outcomes revealed only when chosen
    assert "Educational simulation" in session["notice"]  # REQ-RP-009
    assert "not a legal or moral judgement" in session["score_meaning"]  # REQ-RP-015

    first = await choose(client, reader, session["id"], tree.unlawful)
    assert first.status_code == 201
    step = first.json()["data"]["step"]
    assert (step["status"], step["score_delta"]) == ("prohibited", -3)  # REQ-RP-007: a step
    assert step["citations"] and step["explanation"] and step["consequence"]  # REQ-RP-006
    assert first.json()["data"]["session"]["current_node"]["id"] == str(tree.middle)
    assert first.json()["data"]["xp_awarded"] == 0

    last = await choose(client, reader, session["id"], tree.closing)
    data = last.json()["data"]
    assert data["session"]["status"] == "completed"
    assert data["session"]["session_score"] == 1  # -3 + 4 (REQ-RP-012)
    assert data["xp_awarded"] == XP
    assert len(data["session"]["steps"]) == 2

    steps = await execute(
        role_play.database,
        select(func.sum(RolePlayStep.score_delta).label("total")),
    )
    assert steps[0]["total"] == 1  # recomputable from role_play_step
    assert [r["xp_amount"] for r in await xp_rows(role_play, reader.user_id)] == [XP]

    after = await choose(client, reader, session["id"], tree.closing)
    assert after.status_code == 409  # REQ-RP-005: a completed session takes no decision
    assert after.json()["error"]["code"] == "CONFLICT_INVALID_TRANSITION"


async def test_a_second_completion_or_a_new_version_awards_no_more_xp(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    role_id = await role_play.role()
    tree = await role_play.tree(role_id)
    for _ in range(2):
        session = (await start(client, reader, tree.scenario_id)).json()["data"]
        await choose(client, reader, session["id"], tree.lawful)
        await choose(client, reader, session["id"], tree.closing)
    newer = await role_play.tree(role_id, version="2", supersedes_id=tree.scenario_id)
    session = (await start(client, reader, newer.scenario_id)).json()["data"]
    await choose(client, reader, session["id"], newer.lawful)
    done = await choose(client, reader, session["id"], newer.closing)

    assert done.json()["data"]["xp_awarded"] == 0  # D2: once per user per scenario lineage
    assert [r["xp_amount"] for r in await xp_rows(role_play, reader.user_id)] == [XP]


async def test_an_active_session_is_resumed_not_duplicated(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    first = await start(client, reader, tree.scenario_id)
    again = await start(client, reader, tree.scenario_id)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["data"]["id"] == first.json()["data"]["id"]
    assert again.json()["meta"]["resumed"] is True
    fetched = await client.get(f"{SESSIONS}/{first.json()['data']['id']}", headers=auth(reader))
    assert fetched.status_code == 200


# ------------------------------------------------------------------ replay and conflicts


async def test_a_repeated_key_replays_the_original_result_and_a_reused_key_is_refused(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]
    headers = key()

    original = await choose(client, reader, session["id"], tree.lawful, headers)
    replay = await choose(client, reader, session["id"], tree.lawful, headers)
    reused = await choose(client, reader, session["id"], tree.unlawful, headers)

    assert (original.status_code, replay.status_code) == (201, 200)
    assert replay.json()["meta"]["replayed"] is True
    assert replay.json()["data"]["step"] == original.json()["data"]["step"]
    assert reused.status_code == 409
    assert reused.json()["error"]["code"] == "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    steps = await execute(
        role_play.database, select(func.count().label("n")).select_from(RolePlayStep)
    )
    assert steps[0]["n"] == 1


async def test_concurrent_completions_award_xp_once(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]
    await choose(client, reader, session["id"], tree.lawful)
    headers = key()

    results = await asyncio.gather(
        *(choose(client, reader, session["id"], tree.closing, headers) for _ in range(3))
    )

    assert sorted(r.status_code for r in results) == [200, 200, 201]
    assert {r.json()["data"]["xp_awarded"] for r in results} == {XP}
    assert [r["xp_amount"] for r in await xp_rows(role_play, reader.user_id)] == [XP]


async def test_an_option_of_another_node_is_an_invalid_transition(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]

    wrong = await choose(client, reader, session["id"], tree.closing)  # an option of `middle`
    unknown = await choose(client, reader, session["id"], uuid.uuid4())

    assert wrong.status_code == unknown.status_code == 409
    assert wrong.json()["error"]["code"] == "CONFLICT_INVALID_TRANSITION"


async def test_a_withdrawn_scenario_takes_no_new_decision_but_keeps_its_history(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]
    await choose(client, reader, session["id"], tree.lawful)
    await role_play.withdraw(tree.scenario_id)

    refused = await choose(client, reader, session["id"], tree.closing)
    history = await client.get(f"{SESSIONS}/{session['id']}", headers=auth(reader))

    assert refused.status_code == 409
    assert history.status_code == 200
    (step,) = history.json()["data"]["steps"]
    assert step["explanation"] == "Fixture explanation (permitted)"  # the snapshot


# ------------------------------------------------------------------ ownership


async def test_another_accounts_session_is_not_found(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]
    other = await sign_in(client, role_play.database, "other-reader@example.org")

    read = await client.get(f"{SESSIONS}/{session['id']}", headers=auth(other))
    decided = await choose(client, other, session["id"], tree.lawful)

    assert read.status_code == decided.status_code == 404
    steps = await execute(
        role_play.database, select(func.count().label("n")).select_from(RolePlayStep)
    )
    assert steps[0]["n"] == 0


async def test_a_decision_needs_authentication_and_a_valid_key(
    client: AsyncClient, reader: SignedIn, role_play: RolePlay
) -> None:
    tree = await ready(role_play)
    session = (await start(client, reader, tree.scenario_id)).json()["data"]
    url = f"{SESSIONS}/{session['id']}/decisions"

    anonymous = await client.post(url, json={"option_id": str(tree.lawful)}, headers=key())
    no_key = await client.post(url, json={"option_id": str(tree.lawful)}, headers=auth(reader))
    extra = await client.post(
        url,
        json={"option_id": str(tree.lawful), "score_delta": 99},
        headers={**auth(reader), **key()},
    )

    assert anonymous.status_code == 401
    assert no_key.status_code == extra.status_code == 400
