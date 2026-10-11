"""``POST /api/v1/auth/deletion/cancel`` — races. §47.1; ADR 0011 (D5, D7).

Deterministic, never timed: the test holds the account's row lock in its own
transaction and starts a request only once ``pg_stat_activity`` shows the one
before it waiting; released, PostgreSQL grants the waiters in order. The
deadline is judged with the clock read once the lock is held. No purge job
exists (ADR 0011 D7; blocked by ADR 0010 C1): the purge side is a transaction
shaped as one must be — ``FOR UPDATE`` under the eligibility condition — and is
not verification of a purge.

A sign-in or refresh that checked the account before its deletion is paused by
a one-shot gate on the real repository's refresh-row insert — after its checks
and after minting its tokens — while the real deletion and restoration run; it
is then released. Its tokens are stamped in the restoration's own second, or
two seconds after it (clocks differing between instances), through the app's
token service with a pinned clock. Whatever the order, no such request leaves a
usable session behind the restoration. Every credential is synthetic.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import Settings
from app.core.passwords import PasswordHasher
from app.core.tokens import TokenService
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from tests.auth.conftest import (
    AppFactory,
    ClientFactory,
    bearer,
    password,
    seed_account,
    warm_database_pool,
)
from tests.auth.deletion_cancel_support import (
    CANCELLING_PEER,
    LOGIN,
    ME,
    cancel,
    clock_at,
    live_tokens,
    login,
    pending,
    stored_user,
    until_waiting,
)


@pytest.fixture
async def app(app_for: AppFactory, auth_settings: Settings) -> FastAPI:
    """An app with room in its pool for every request of a race, warmed so cold
    connection set-up stays out of it — as ``test_me_delete_races.py`` does. The
    suite's default pool of two would make a third request wait on the pool,
    not on the row lock the test observes."""
    built = app_for(auth_settings.model_copy(update={"db_pool_size": 8}))
    await warm_database_pool(built, 6)
    return built


@pytest.fixture
def canceller(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    """Cancellations from their own peer, so set-up sign-ins do not use their limit."""
    return client_for(app, CANCELLING_PEER)


@pytest.fixture
async def locks(database: SecretStr) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database.get_secret_value(), pool_size=2, hide_parameters=True)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_a_cancellation_that_waited_on_the_lock_across_the_deadline_is_too_late(
    app: FastAPI,
    client: AsyncClient,
    canceller: AsyncClient,
    database: SecretStr,
    locks: AsyncEngine,
) -> None:
    """The deadline is judged with the clock read once the row is locked, not when
    the request began: time passes while the lock is held elsewhere."""
    deadline = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=1)
    user_id, email, secret, _ = await pending(database, client, purge_after=deadline)
    now = {"value": deadline - timedelta(minutes=5)}  # before: the request starts in time
    clock_at(app, lambda: now["value"])
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == user_id).with_for_update())
        cancelling = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 1)
        now["value"] = deadline  # the deadline arrives while it waits
        await transaction.rollback()
        response = await cancelling

    assert response.json()["error"]["code"] == "FORBIDDEN_ACCOUNT_DELETION_PENDING"
    row = await stored_user(database, user_id)
    assert row is not None and row["status"] is UserStatus.DELETION_REQUESTED


async def test_two_cancellations_at_once_restore_once(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr, locks: AsyncEngine
) -> None:
    user_id, email, secret, _ = await pending(database, client)
    async with locks.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(select(User.id).where(User.id == user_id).with_for_update())
        first = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 1)
        later = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 2)
        await transaction.rollback()
        answers = sorted([(await first).status_code, (await later).status_code])

    assert answers == [200, 409]
    assert await live_tokens(database, user_id) == 1


async def test_a_purge_that_locks_the_account_first_wins_and_cancellation_finds_nothing(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr, locks: AsyncEngine
) -> None:
    """A purge-shaped transaction locks the eligible row, deletes it and commits;
    the cancellation waiting on that lock then matches no row."""
    user_id, email, secret, _ = await pending(database, client)
    async with locks.connect() as purge:
        transaction = await purge.begin()
        locked = await purge.execute(
            select(User.id)
            .where(User.id == user_id, User.status == UserStatus.DELETION_REQUESTED)
            .with_for_update()
        )
        assert locked.scalar_one() == user_id
        cancelling = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 1)
        await purge.execute(delete(User).where(User.id == user_id))
        await transaction.commit()
        response = await cancelling

    assert response.status_code == 401  # gone: as if it never existed
    assert await stored_user(database, user_id) is None


async def test_a_cancellation_that_commits_first_leaves_a_purge_nothing_eligible(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr, locks: AsyncEngine
) -> None:
    """A purge-shaped transaction waiting on the cancellation's lock re-checks its
    condition once granted, and finds the account no longer eligible."""
    user_id, email, secret, _ = await pending(database, client)
    async with locks.connect() as holder:
        hold = await holder.begin()
        await holder.execute(select(User.id).where(User.id == user_id).with_for_update())
        cancelling = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 1)
        await hold.rollback()  # the cancellation takes the lock and commits
        assert (await cancelling).status_code == 200

    async with locks.connect() as purge:
        eligible = await purge.execute(
            select(User.id)
            .where(
                User.id == user_id,
                User.status == UserStatus.DELETION_REQUESTED,
                User.purge_after <= datetime.now(UTC) + timedelta(days=31),
            )
            .with_for_update()
        )
        assert eligible.first() is None
    row = await stored_user(database, user_id)
    assert row is not None and row["status"] is UserStatus.ACTIVE


# ------------------------------------------------------------------- issuance racing restoration

SIGNING_IN_PEER = "198.51.100.48"
WAIT_S = 30  # bounds every wait: a failure is reported, never a hang
REFRESH = "/api/v1/auth/refresh"


class _InsertGate:
    """Holds the next refresh-row insert, on the real repository method, until
    released: the request has checked the account and minted its tokens."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self._armed = True
        original: Callable[..., Awaitable[None]] = AuthRepository.insert_refresh_token
        gate = self

        async def held(repo: AuthRepository, **values: object) -> None:
            if gate._armed:
                gate._armed = False
                gate.entered.set()
                await gate.release.wait()
            await original(repo, **values)

        monkeypatch.setattr(AuthRepository, "insert_refresh_token", held)


def _pin_tokens(app: FastAPI, settings: Settings) -> dict[str, int]:
    """The app's token clock, read from the returned holder."""
    clock = {"now": int(time.time())}
    app.state.token_service = TokenService(settings, clock=lambda: clock["now"])
    return clock


async def _active(database: SecretStr) -> tuple[uuid.UUID, str, str]:
    email, secret = f"racer-{uuid.uuid4().hex[:8]}@example.test", password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    return user_id, email, secret


async def _assert_only_the_restored_session(
    client: AsyncClient,
    database: SecretStr,
    user_id: uuid.UUID,
    old: dict[str, object],
    restored: dict[str, object],
) -> None:
    assert (await client.get(ME, headers=bearer(str(restored["access_token"])))).status_code == 200
    stale = await client.get(ME, headers=bearer(str(old["access_token"])))
    assert stale.status_code == 401
    refreshed = await client.post(REFRESH, json={"refresh_token": old["refresh_token"]})
    assert refreshed.status_code == 401
    assert await live_tokens(database, user_id) == 1


@pytest.mark.parametrize("stamped_after", [0, 2], ids=["same second", "2 s later"])
async def test_a_sign_in_that_read_the_account_before_deletion_leaves_no_session(
    app: FastAPI,
    client: AsyncClient,
    client_for: ClientFactory,
    canceller: AsyncClient,
    database: SecretStr,
    locks: AsyncEngine,
    auth_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    stamped_after: int,
) -> None:
    user_id, email, secret = await _active(database)
    first = await login(client, email, secret)  # the session used to delete
    clock = _pin_tokens(app, auth_settings)
    restoration_second = clock["now"]
    clock["now"] = restoration_second + stamped_after
    gate = _InsertGate(monkeypatch)
    signing_in = client_for(app, SIGNING_IN_PEER)

    late_login = asyncio.create_task(
        signing_in.post(LOGIN, json={"email": email, "password": secret})
    )
    try:
        await asyncio.wait_for(gate.entered.wait(), WAIT_S)  # checked, minted, KEY SHARE held
        deleted = await asyncio.wait_for(
            client.request(
                "DELETE", ME, json={"password": secret}, headers=bearer(first["access_token"])
            ),
            WAIT_S,
        )
        assert deleted.status_code == 202  # a deletion does not wait on sign-ins
        clock["now"] = restoration_second
        cancelling = asyncio.create_task(cancel(canceller, email, secret))
        await until_waiting(locks, 1)  # the restoration waits for the sign-in
    finally:
        gate.release.set()  # never leave the sign-in held, even on a failure
    late = await asyncio.wait_for(late_login, WAIT_S)
    restored = await asyncio.wait_for(cancelling, WAIT_S)

    assert late.status_code == 200, late.text
    assert restored.status_code == 200, restored.text
    await _assert_only_the_restored_session(
        client, database, user_id, late.json()["data"], restored.json()["data"]
    )


@pytest.mark.parametrize("stamped_after", [0, 2], ids=["same second", "2 s later"])
async def test_a_refresh_that_read_the_account_before_deletion_leaves_no_session(
    app: FastAPI,
    client: AsyncClient,
    canceller: AsyncClient,
    database: SecretStr,
    locks: AsyncEngine,
    auth_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    stamped_after: int,
) -> None:
    user_id, email, secret = await _active(database)
    first = await login(client, email, secret)
    clock = _pin_tokens(app, auth_settings)
    restoration_second = clock["now"]
    clock["now"] = restoration_second + stamped_after
    gate = _InsertGate(monkeypatch)

    rotating = asyncio.create_task(
        client.post(REFRESH, json={"refresh_token": first["refresh_token"]})
    )
    try:
        await asyncio.wait_for(gate.entered.wait(), WAIT_S)  # checked, minted, row held
        deleting = asyncio.create_task(
            client.request(
                "DELETE", ME, json={"password": secret}, headers=bearer(first["access_token"])
            )
        )
        await until_waiting(locks, 1)  # the deletion's revocation waits on that row
    finally:
        gate.release.set()  # never leave the refresh held, even on a failure
    rotated = await asyncio.wait_for(rotating, WAIT_S)
    assert (await asyncio.wait_for(deleting, WAIT_S)).status_code == 202
    clock["now"] = restoration_second
    restored = await cancel(canceller, email, secret)

    assert rotated.status_code == 200, rotated.text
    assert restored.status_code == 200, restored.text
    await _assert_only_the_restored_session(
        client, database, user_id, rotated.json()["data"], restored.json()["data"]
    )
