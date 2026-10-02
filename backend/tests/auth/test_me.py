"""``GET`` and ``PATCH /api/v1/auth/me`` — the profile, the fields sent, identity
and races. ADR 0011 (K1, C1, C3, C5, C6, C9); Stage 8 decisions S8-D2 to S8-D5.

Bearer, upstream and integrity failures and logs are in ``test_me_failures.py``.
Races are deterministic: the test holds the account's row lock in its own
transaction and starts each request only once PostgreSQL reports the one before
waiting on a lock.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import time
from collections.abc import AsyncIterator
from datetime import UTC
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    SignedIn,
    bearer,
    execute,
    sign_in,
    warm_database_pool,
)

ME = "/api/v1/auth/me"
PROFILE_FIELDS = {"id", "email", "display_name", "timezone_offset_minutes", "created_at"}
RATE_LIMIT_HEADERS = ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
TZ = "timezone_offset_minutes"


@pytest.fixture
async def signed(client: AsyncClient, database: SecretStr) -> SignedIn:
    user = await sign_in(client, database, "Reader@Example.ORG")
    await execute(  # a profile with a value in every field, so each change shows
        database,
        update(User).where(User.id == user.user_id).values(display_name="Reader One", **{TZ: 60}),
    )
    return user


@pytest.fixture
async def other(client: AsyncClient, database: SecretStr) -> SignedIn:
    return await sign_in(client, database, "someone.else@example.org")


async def _get(client: AsyncClient, token: str, **params: str) -> Response:
    return await client.get(ME, params=params, headers=bearer(token))


async def _patch(client: AsyncClient, token: str, body: Any, **params: str) -> Response:
    return await client.patch(ME, json=body, params=params, headers=bearer(token))


async def _row(database: SecretStr, user: SignedIn) -> dict[str, Any]:
    (row,) = await execute(database, select(User.__table__).where(User.id == user.user_id))
    return row


def _profile(row: dict[str, Any]) -> dict[str, Any]:
    """What ``UserProfile`` must say about a stored account (K1, C9)."""
    return {
        "id": str(row["id"]),
        "email": row["email"],
        "display_name": row["display_name"],
        TZ: row[TZ],
        "created_at": row["created_at"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _assert_plain_200(response: Response) -> None:
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "WWW-Authenticate" not in response.headers
    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)  # no limit (L13)


# ------------------------------------------------------------------- GET


async def test_get_is_the_callers_stored_profile_in_the_envelope(
    client: AsyncClient, signed: SignedIn, database: SecretStr
) -> None:
    row = await _row(database, signed)

    response = await _get(client, signed.access_token)

    _assert_plain_200(response)
    assert response.json() == {"data": _profile(row), "meta": {}}
    assert set(response.json()["data"]) == PROFILE_FIELDS  # no hash, status or other column
    assert row["password_hash"] not in response.text


async def test_get_reads_the_account_as_it_is_stored_now(
    client: AsyncClient, signed: SignedIn, database: SecretStr
) -> None:
    await execute(
        database,
        update(User).where(User.id == signed.user_id).values(display_name="Changed", **{TZ: -90}),
    )

    data = (await _get(client, signed.access_token)).json()["data"]

    assert (data["display_name"], data[TZ]) == ("Changed", -90)


async def test_get_takes_identity_from_the_token_alone(
    client: AsyncClient, signed: SignedIn, other: SignedIn
) -> None:
    response = await _get(
        client,
        signed.access_token,
        user_id=str(other.user_id),
        id=str(other.user_id),
        sub=str(other.user_id),
        email=other.email,
    )

    _assert_plain_200(response)
    assert response.json()["data"]["id"] == str(signed.user_id)
    assert other.email not in response.text
    assert (await _get(client, other.access_token)).json()["data"]["id"] == str(other.user_id)


# ----------------------------------------------------------------- PATCH


@pytest.mark.parametrize(
    "body",
    [
        {"display_name": "Reader Two"},
        {TZ: 330},
        {"display_name": "Reader Two", TZ: -300},
        {"display_name": None},
        {TZ: -720},
        {TZ: 840},
    ],
    ids=["display-name", "timezone", "both", "clear-display-name", "offset-min", "offset-max"],
)
async def test_patch_writes_only_the_fields_sent(
    client: AsyncClient,
    signed: SignedIn,
    other: SignedIn,
    database: SecretStr,
    body: dict[str, Any],
) -> None:
    before, other_before = await _row(database, signed), await _row(database, other)

    response = await _patch(client, signed.access_token, body)

    _assert_plain_200(response)
    after = await _row(database, signed)
    assert response.json() == {"data": _profile(after), "meta": {}}
    assert {name: after[name] for name in body} == body
    changed = {name for name in after if after[name] != before[name]}
    assert changed == {name for name in body if body[name] != before[name]} | {"updated_at"}
    assert after["updated_at"] > before["updated_at"]
    assert await _row(database, other) == other_before
    assert (await _get(client, signed.access_token)).json() == response.json()  # as stored


async def test_patch_takes_identity_from_the_token_alone(
    client: AsyncClient, signed: SignedIn, other: SignedIn, database: SecretStr
) -> None:
    other_before = await _row(database, other)

    response = await _patch(
        client, signed.access_token, {"display_name": "Reader Two"}, user_id=str(other.user_id)
    )

    _assert_plain_200(response)
    assert response.json()["data"]["id"] == str(signed.user_id)
    assert (await _row(database, signed))["display_name"] == "Reader Two"
    assert await _row(database, other) == other_before


_REJECTED: dict[str, tuple[Any, list[dict[str, str]]]] = {
    "empty": ({}, [{"field": "body", "issue": "is not valid"}]),
    "blank-name": (
        {"display_name": "   "},
        [{"field": "display_name", "issue": "must be at least 1 characters"}],
    ),
    "long-name": (
        {"display_name": "n" * 65},
        [{"field": "display_name", "issue": "must be at most 64 characters"}],
    ),
    "control-name": (
        {"display_name": "Rea\x00der"},
        [{"field": "display_name", "issue": "is not valid"}],
    ),
    "offset-below": ({TZ: -721}, [{"field": TZ, "issue": "must be ≥ -720"}]),
    "offset-above": ({TZ: 841}, [{"field": TZ, "issue": "must be ≤ 840"}]),
    "offset-string": ({TZ: "60"}, [{"field": TZ, "issue": "must be a whole number"}]),
    "offset-float": ({TZ: 60.5}, [{"field": TZ, "issue": "must be a whole number"}]),
    "offset-boolean": ({TZ: True}, [{"field": TZ, "issue": "must be a whole number"}]),
    "offset-null": ({TZ: None}, [{"field": TZ, "issue": "must be a whole number"}]),
    "array": ([{"display_name": "Reader"}], [{"field": "body", "issue": "is not valid"}]),
}


@pytest.mark.parametrize(("body", "details"), _REJECTED.values(), ids=_REJECTED)
async def test_a_rejected_update_is_a_400_and_writes_nothing(
    client: AsyncClient,
    signed: SignedIn,
    database: SecretStr,
    body: Any,
    details: list[dict[str, str]],
) -> None:
    before = await _row(database, signed)

    response = await _patch(client, signed.access_token, body)

    assert response.status_code == 400
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("VALIDATION_FAILED", details)
    assert "WWW-Authenticate" not in response.headers  # a 400 names no scheme
    assert not any(name in response.headers for name in RATE_LIMIT_HEADERS)
    assert await _row(database, signed) == before


@pytest.mark.parametrize("field", ["email", "password", "status", "id", "user_id"])
async def test_a_field_that_is_not_editable_is_neither_named_nor_echoed(
    client: AsyncClient, signed: SignedIn, database: SecretStr, field: str
) -> None:
    before = await _row(database, signed)
    value = "v" + secrets.token_hex(12)

    response = await _patch(client, signed.access_token, {"display_name": "Reader", field: value})

    assert response.status_code == 400
    details = response.json()["error"]["details"]
    assert details == [{"field": "body", "issue": "contains a field that isn't allowed"}]
    assert field not in re.findall(r"[A-Za-z_]+", response.text)  # "id" is in "request_id"
    assert value not in response.text
    assert await _row(database, signed) == before


# ------------------------------------------------------------------- races


@pytest.fixture
async def racing(
    app_for: AppFactory, auth_settings: Settings, client_for: ClientFactory, database: SecretStr
) -> tuple[AsyncClient, SignedIn]:
    app: FastAPI = app_for(auth_settings.model_copy(update={"db_pool_size": 6}))
    client = client_for(app)
    user = await sign_in(client, database, "Racer@Example.ORG")
    await warm_database_pool(app, 4)
    return client, user


@pytest.fixture
async def locks(database: SecretStr) -> AsyncIterator[AsyncEngine]:
    """The test's own connections: one holds a row lock, another watches the waiters."""
    engine = create_async_engine(database.get_secret_value(), pool_size=2, hide_parameters=True)
    try:
        yield engine
    finally:
        await engine.dispose()


async def _until_waiting(engine: AsyncEngine, count: int) -> None:
    """Return once ``count`` statements of this database wait on a lock.

    ``pg_stat_activity`` is PostgreSQL's live view, so the condition is the
    actual lock state, polled; the deadline only bounds a failure.
    """
    deadline = time.monotonic() + 10
    query = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with engine.connect() as observer:
        while int(await observer.scalar(query) or 0) < count:
            assert time.monotonic() < deadline, "the request never waited on the lock"
            await asyncio.sleep(0.01)


async def test_two_patches_at_once_both_succeed_and_the_later_one_stays(
    racing: tuple[AsyncClient, SignedIn], locks: AsyncEngine, database: SecretStr
) -> None:
    """S8-D4: last writer wins; no ETag, no conflict answer."""
    client, user = racing
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == user.user_id).with_for_update())
        first = asyncio.create_task(_patch(client, user.access_token, {"display_name": "First"}))
        await _until_waiting(locks, 1)
        second = asyncio.create_task(_patch(client, user.access_token, {"display_name": "Second"}))
        await _until_waiting(locks, 2)
        await transaction.rollback()  # release: PostgreSQL grants the waiters in order

        responses = await asyncio.gather(first, second)

    assert [response.status_code for response in responses] == [200, 200]
    assert [r.json()["data"]["display_name"] for r in responses] == ["First", "Second"]
    assert (await _row(database, user))["display_name"] == "Second"


async def test_a_patch_waiting_on_an_account_that_stops_being_active_writes_nothing(
    racing: tuple[AsyncClient, SignedIn], locks: AsyncEngine, database: SecretStr
) -> None:
    """S8-D4: authenticated while active; by the time its update runs, it is not."""
    client, user = racing
    before = await _row(database, user)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(
            update(User).where(User.id == user.user_id).values(status=UserStatus.DISABLED)
        )
        pending = asyncio.create_task(_patch(client, user.access_token, {"display_name": "Late"}))
        await _until_waiting(locks, 1)  # authenticated (still active), now held on the row
        await transaction.commit()

        response = await pending

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    after = await _row(database, user)
    assert after["status"] is UserStatus.DISABLED
    assert (after["display_name"], after[TZ]) == (before["display_name"], before[TZ])
