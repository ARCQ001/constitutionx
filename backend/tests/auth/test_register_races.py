"""Duplicate registrations and races — ADR 0011 (K3); Stage 5 decision S5-D3
and corrections C1, C2.

``email_taken`` spares Argon2 work on the common duplicate; the unique
constraint alone decides a race. Each duplicate below comes from its own peer
address, so the registration limit (3 per hour per IP) never interferes.
"""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import QueuePool

from app.core.config import Settings
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    CountingHasher,
    password,
    stored_users,
)

PATH = "/api/v1/auth/register"
EMAIL = "Reader@Example.ORG"


def _peer(index: int) -> str:
    return f"198.51.100.{index + 1}"


async def _warm_database_pool(app: FastAPI, connections: int) -> None:
    """Open ``connections`` of the app's pooled database connections, one at a
    time, prove each usable, and hand them all back to the pool.

    Setting up a connection (TCP and password authentication) is kept out of
    the race: under coverage tracing on a slow machine, ten set-ups at once can
    outlast the 2 s connect timeout (ADR 0011, D12). The race itself — ten
    simultaneous requests — is unchanged; nothing is written here.
    """
    engine: AsyncEngine = app.state.database.engine
    async with AsyncExitStack() as held:  # held together, so each is a new connection
        for _ in range(connections):
            connection = await held.enter_async_context(engine.connect())
            assert (await connection.execute(text("SELECT 1"))).scalar_one() == 1
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    assert pool.checkedin() == connections  # all kept open, waiting for the race


def _assert_conflict(response: Response) -> None:
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "CONFLICT_EMAIL_ALREADY_REGISTERED"
    assert error["message"] == "An account with this email already exists."
    assert error["details"] == []


async def _register_first(client: AsyncClient) -> dict[str, Any]:
    response = await client.post(
        PATH, json={"email": EMAIL, "password": password(), "display_name": "First"}
    )
    assert response.status_code == 201
    data: dict[str, Any] = response.json()["data"]
    return data


@pytest.mark.parametrize(
    "duplicate",
    [
        EMAIL,
        "reader@example.org",
        "READER@EXAMPLE.ORG",
        "  Reader@Example.ORG\t",
        "　reader@EXAMPLE.org ",
    ],
    ids=["exact", "lower-case", "upper-case", "padded", "unicode-padded-mixed-case"],
)
async def test_an_existing_duplicate_is_409_with_no_argon2_work(
    app: FastAPI,
    client: AsyncClient,
    client_for: ClientFactory,
    hasher: CountingHasher,
    database: SecretStr,
    duplicate: str,
) -> None:
    await _register_first(client)
    before = await stored_users(database)
    calls_before = hasher.hash_calls

    response = await client_for(app, _peer(0)).post(
        PATH, json={"email": duplicate, "password": password(), "display_name": "Second"}
    )

    _assert_conflict(response)
    assert hasher.hash_calls == calls_before  # the pre-check answered: no Argon2 (C2)
    assert await stored_users(database) == before  # the account is untouched
    assert response.headers["X-RateLimit-Remaining"] == "2"  # it still counted


async def test_a_lost_race_is_409_decided_by_the_unique_constraint(
    app: FastAPI,
    client: AsyncClient,
    client_for: ClientFactory,
    hasher: CountingHasher,
    database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The pre-check is made to miss, as it would for a request that raced the winner."""
    await _register_first(client)
    before = await stored_users(database)

    async def missed(*_: object) -> bool:
        return False

    monkeypatch.setattr(AuthRepository, "email_taken", missed)
    calls_before = hasher.hash_calls

    response = await client_for(app, _peer(1)).post(
        PATH, json={"email": "reader@example.org", "password": password()}
    )

    _assert_conflict(response)
    assert hasher.hash_calls == calls_before + 1  # it hashed, then the insert found the row
    assert await stored_users(database) == before
    assert "unhandled_exception" not in capsys.readouterr().out  # no IntegrityError escaped


async def test_ten_simultaneous_registrations_create_exactly_one_account(
    app_for: AppFactory, auth_settings: Settings, client_for: ClientFactory, database: SecretStr
) -> None:
    app = app_for(auth_settings.model_copy(update={"db_pool_size": 12}))
    variants = [
        "Reader@Example.ORG",
        "  reader@example.org",
        "READER@EXAMPLE.ORG  ",
        "\treader@Example.org",
        "Reader@EXAMPLE.org\n",
        " rEaDeR@example.ORG ",
        "reader@example.ORG",
        " READER@example.org",
        "Reader@example.org",
        "reader@EXAMPLE.ORG　",
    ]
    clients = [client_for(app, _peer(i)) for i in range(len(variants))]
    await _warm_database_pool(app, len(variants))

    responses = await asyncio.gather(
        *(
            client.post(PATH, json={"email": email, "password": password()})
            for client, email in zip(clients, variants, strict=True)
        )
    )

    statuses = [response.status_code for response in responses]
    assert statuses.count(201) == 1
    assert statuses.count(409) == 9
    for response in responses:
        if response.status_code == 409:
            _assert_conflict(response)
    winner = statuses.index(201)
    (row,) = await stored_users(database)
    assert row["email"] == variants[winner].strip()  # the winner's trimmed casing
    assert responses[winner].json()["data"]["email"] == row["email"]


async def test_both_duplicate_paths_give_the_same_409(
    app: FastAPI,
    client: AsyncClient,
    client_for: ClientFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _register_first(client)
    by_precheck = await client_for(app, _peer(2)).post(
        PATH, json={"email": EMAIL, "password": password()}
    )

    async def missed(*_: object) -> bool:
        return False

    monkeypatch.setattr(AuthRepository, "email_taken", missed)
    by_constraint = await client_for(app, _peer(3)).post(
        PATH, json={"email": EMAIL, "password": password()}
    )

    for response in (by_precheck, by_constraint):
        _assert_conflict(response)
    first, second = by_precheck.json()["error"], by_constraint.json()["error"]
    assert {**first, "request_id": ""} == {**second, "request_id": ""}
    for header in ("Content-Type", "Cache-Control", "X-RateLimit-Limit", "X-RateLimit-Remaining"):
        assert by_precheck.headers[header] == by_constraint.headers[header]
