"""Account queries on PostgreSQL — ADR 0011 (K1, D5, D7, C11); Stage 8 decisions
S8-D4 and S8-D7.

Two groups run on the suite's own test database. What each query writes is
checked inside a transaction that is always rolled back (``session``).
Durability, rollback and the row lock are checked across real, committed
transactions, each on its own fresh account, deleted afterwards. A waiting
statement is recognised by PostgreSQL's own ``pg_blocking_pids``, never by
elapsed time. Emails, hashes and tokens are synthetic.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, event, func, insert, select, text, update
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from tests.database import factories
from tests.database.factories import PLACEHOLDER_HASH

AT = datetime(2026, 10, 1, 9, 30, 15, 123_456, tzinfo=UTC)
PURGE = AT + timedelta(days=30)  # computed by the caller; the query only stores it
LATER = AT + timedelta(minutes=5)
ISSUED = datetime(2026, 9, 30, 4, 5, 6, tzinfo=UTC)
EXPIRES = ISSUED + timedelta(days=30)
EARLIER = ISSUED + timedelta(hours=1)
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)

Write = Callable[[AuthRepository, uuid.UUID], Coroutine[Any, Any, object]]
WRITES: dict[str, Write] = {
    "update_profile": lambda repo, user_id: repo.update_profile(
        user_id, {"display_name": "Reader Two", "timezone_offset_minutes": 60}
    ),
    "request_deletion": lambda repo, user_id: repo.request_deletion(user_id, AT, PURGE),
    "revoke_refresh_tokens_of": lambda repo, user_id: repo.revoke_refresh_tokens_of(user_id, AT),
}
ACCOUNT_WRITES = {name: WRITES[name] for name in ("update_profile", "request_deletion")}
Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def repo(session: AsyncSession) -> AuthRepository:
    return AuthRepository(session)


async def _account(session: AsyncSession, **values: Any) -> User:
    """An active account; ``values`` replace the defaults in the insert itself."""
    email = f"{factories.unique('reader')}@example.test"
    defaults = {"display_name": "Reader", "timezone_offset_minutes": 0, "status": UserStatus.ACTIVE}
    return await factories.add(
        session, User(email=email, password_hash=PLACEHOLDER_HASH, **(defaults | values))
    )


async def _stored(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Every column of the account as the database holds it, not as the session has it."""
    row = (await session.execute(select(*User.__table__.columns).where(User.id == user_id))).one()
    return dict(row._mapping)


#: Every token column but ``updated_at``, which its own ``onupdate`` maintains.
_TOKEN_COLUMNS = [c for c in RefreshToken.__table__.columns if c.name != "updated_at"]


async def _tokens(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, dict[str, Any]]:
    rows = await session.execute(select(*_TOKEN_COLUMNS).where(RefreshToken.user_id == user_id))
    return {row.jti: dict(row._mapping) for row in rows}


async def _token(session: AsyncSession, user_id: uuid.UUID, **values: Any) -> uuid.UUID:
    jti = uuid.uuid4()
    await session.execute(
        insert(RefreshToken).values(
            user_id=user_id, jti=jti, issued_at=ISSUED, expires_at=EXPIRES, **values
        )
    )
    return jti


@contextmanager
def _statements(db: AsyncConnection) -> Iterator[list[tuple[str, Any]]]:
    """Every statement sent on ``db`` while the block runs, with its parameters."""
    seen: list[tuple[str, Any]] = []
    connection = db.sync_connection
    assert connection is not None

    def capture(*args: Any) -> None:
        seen.append((args[2], args[3]))

    event.listen(connection, "before_cursor_execute", capture)
    try:
        yield seen
    finally:
        event.remove(connection, "before_cursor_execute", capture)


# ------------------------------------------------------- update_profile


@pytest.mark.parametrize(
    "values",
    [
        {"display_name": "Reader Two"},
        {"timezone_offset_minutes": 330},
        {"display_name": "Reader Two", "timezone_offset_minutes": -300},
        {"display_name": None},
    ],
    ids=["display-name", "timezone", "both", "clear-display-name"],
)
async def test_an_update_writes_only_the_fields_given(
    session: AsyncSession, repo: AuthRepository, values: dict[str, object]
) -> None:
    user = await _account(session)
    other = await _account(session)
    before, other_before = await _stored(session, user.id), await _stored(session, other.id)

    updated = await repo.update_profile(user.id, values)

    assert updated is not None
    assert updated.id == user.id
    assert {name: getattr(updated, name) for name in values} == values  # what is returned
    after = await _stored(session, user.id)
    assert {name: after[name] for name in values} == values  # what is stored
    changed = {name for name in after if after[name] != before[name]} - {"updated_at"}
    assert changed == set(values)  # email, password_hash, status and the rest untouched
    assert await _stored(session, other.id) == other_before


async def test_an_update_advances_updated_at_by_the_columns_own_rule(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session, updated_at=LONG_AGO)

    await repo.update_profile(user.id, {"display_name": "Reader Two"})

    stored = (await _stored(session, user.id))["updated_at"]
    assert stored == await session.scalar(select(func.now()))  # the database's clock
    assert stored > LONG_AGO


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"email": "x@example.test"},
        {"password_hash": PLACEHOLDER_HASH},
        {"status": UserStatus.DISABLED},
        {"id": uuid.uuid4()},
        {"user_id": uuid.uuid4()},
        {"display_name": "Reader", "deletion_requested_at": AT},
    ],
    ids=["nothing", "email", "password-hash", "status", "id", "user-id", "one-of-each"],
)
async def test_an_update_of_any_other_column_is_refused_before_the_database(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository, values: dict[str, object]
) -> None:
    user = await _account(session)

    with _statements(db) as seen, pytest.raises(ValueError, match="writes only"):
        await repo.update_profile(user.id, values)

    assert seen == []


# ------------------------------------------- both account writes alike


@pytest.mark.parametrize("write", ACCOUNT_WRITES.values(), ids=ACCOUNT_WRITES)
@pytest.mark.parametrize(
    "status",
    [UserStatus.DISABLED, UserStatus.DELETION_REQUESTED, None],
    ids=["disabled", "deletion-requested", "null-status"],
)
async def test_an_account_that_is_not_active_is_left_alone(
    session: AsyncSession, status: UserStatus | None, write: Write
) -> None:
    user = await _account(session)
    await session.execute(update(User).where(User.id == user.id).values(status=status))  # NULL too
    before = await _stored(session, user.id)

    assert await write(AuthRepository(session), user.id) is None
    assert await _stored(session, user.id) == before


@pytest.mark.parametrize("write", ACCOUNT_WRITES.values(), ids=ACCOUNT_WRITES)
async def test_an_unknown_account_matches_nothing(session: AsyncSession, write: Write) -> None:
    other = await _account(session)
    before = await _stored(session, other.id)

    assert await write(AuthRepository(session), uuid.uuid4()) is None
    assert await _stored(session, other.id) == before


@pytest.mark.parametrize(
    ("write", "columns"),
    [
        (WRITES["update_profile"], ["display_name=", "timezone_offset_minutes="]),
        (WRITES["request_deletion"], ["status=", "deletion_requested_at=", "purge_after="]),
    ],
    ids=ACCOUNT_WRITES,
)
async def test_each_write_is_one_conditional_update_on_the_primary_key(
    session: AsyncSession, db: AsyncConnection, write: Write, columns: list[str]
) -> None:
    user = await _account(session)

    with _statements(db) as seen:
        await write(AuthRepository(session), user.id)

    ((statement, _),) = seen  # one statement: every column changes together, or none does
    assert statement.startswith('UPDATE "user" SET')
    assert all(column in statement for column in columns)
    assert 'WHERE "user".id = ' in statement
    assert '"user".status = ' in statement
    assert "RETURNING" in statement


# ----------------------------------------------------- request_deletion


async def test_a_deletion_request_marks_the_account_with_both_times(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session, display_name="Reader One", timezone_offset_minutes=330)
    other = await _account(session)
    before, other_before = await _stored(session, user.id), await _stored(session, other.id)

    marked = await repo.request_deletion(user.id, AT, PURGE)

    assert marked is not None
    assert (marked.id, marked.status) == (user.id, UserStatus.DELETION_REQUESTED)
    assert (marked.deletion_requested_at, marked.purge_after) == (AT, PURGE)
    after = await _stored(session, user.id)
    assert after["status"] is UserStatus.DELETION_REQUESTED
    assert (after["deletion_requested_at"], after["purge_after"]) == (AT, PURGE)  # exactly
    changed = {name for name in after if after[name] != before[name]} - {"updated_at"}
    assert changed == {"status", "deletion_requested_at", "purge_after"}
    assert await _stored(session, other.id) == other_before


async def test_a_second_request_never_overwrites_the_first_times(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session)
    await repo.request_deletion(user.id, AT, PURGE)

    assert await repo.request_deletion(user.id, LATER, LATER + timedelta(days=30)) is None

    after = await _stored(session, user.id)
    assert (after["deletion_requested_at"], after["purge_after"]) == (AT, PURGE)


# --------------------------------------------- revoke_refresh_tokens_of


async def test_every_live_token_of_the_user_is_revoked_and_nothing_else(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session)
    other = await _account(session)
    live = [await _token(session, user.id) for _ in range(3)]
    successor = uuid.uuid4()
    revoked = [
        await _token(session, user.id, revoked_at=EARLIER, replaced_by=successor),
        await _token(session, user.id, revoked_at=EARLIER),
    ]
    await _token(session, other.id)
    before, other_before = await _tokens(session, user.id), await _tokens(session, other.id)

    count = await repo.revoke_refresh_tokens_of(user.id, AT)

    assert count == len(live) == 3
    after = await _tokens(session, user.id)
    for jti in live:
        assert after[jti]["revoked_at"] == AT  # exactly the time given
        assert {**after[jti], "revoked_at": None} == before[jti]  # jti, expiry, user… kept
    for jti in revoked:
        assert after[jti] == before[jti]  # already revoked: time and successor kept
    assert after[revoked[0]]["replaced_by"] == successor
    assert await _tokens(session, other.id) == other_before


async def test_with_no_live_token_nothing_is_revoked(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session)
    await _token(session, user.id, revoked_at=EARLIER)
    before = await _tokens(session, user.id)

    assert await repo.revoke_refresh_tokens_of(user.id, AT) == 0
    assert await repo.revoke_refresh_tokens_of(uuid.uuid4(), AT) == 0
    assert await _tokens(session, user.id) == before


async def test_a_second_revocation_finds_nothing_left(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await _account(session)
    await _token(session, user.id)

    assert await repo.revoke_refresh_tokens_of(user.id, AT) == 1
    assert await repo.revoke_refresh_tokens_of(user.id, LATER) == 0
    (token,) = (await _tokens(session, user.id)).values()
    assert token["revoked_at"] == AT  # the first time stays


async def test_revocation_uses_the_user_id_leading_index_unprompted(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository
) -> None:
    """With realistic statistics the planner itself picks the index: no planner
    setting is changed, no hint given and no index added (C11)."""
    ids = [uuid.uuid4() for _ in range(300)]
    await session.execute(
        insert(User),
        [
            {"id": id_, "email": f"{id_.hex}@example.test", "password_hash": PLACEHOLDER_HASH}
            for id_ in ids
        ],
    )
    await session.execute(
        insert(RefreshToken),
        [
            {"user_id": id_, "jti": uuid.uuid4(), "issued_at": ISSUED, "expires_at": EXPIRES}
            for id_ in ids
            for _ in range(10)
        ],
    )
    await session.execute(text("ANALYZE refresh_token"))  # statistics for these rows

    with _statements(db) as seen:
        assert await repo.revoke_refresh_tokens_of(ids[0], AT) == 10

    ((statement, parameters),) = seen
    assert statement.startswith("UPDATE refresh_token SET")
    plan = " ".join(row[0] for row in await db.exec_driver_sql("EXPLAIN " + statement, parameters))
    assert "ix_refresh_token_user_id_expires_at" in plan
    assert "Seq Scan" not in plan


# -------------------------------------------- across committed transactions


@pytest.fixture
async def sessions(migrated_url: SecretStr) -> AsyncIterator[Sessions]:
    engine = create_async_engine(
        migrated_url.get_secret_value(), pool_size=4, max_overflow=0, hide_parameters=True
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.fixture
async def account(sessions: Sessions) -> AsyncIterator[uuid.UUID]:
    """A committed active account with one live token; deleted afterwards (tokens cascade)."""
    async with sessions() as session:
        user = await _account(session)
        await _token(session, user.id)
        await session.commit()
    yield user.id
    async with sessions() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()


async def _committed(
    sessions: Sessions, user_id: uuid.UUID
) -> tuple[dict[str, Any], dict[uuid.UUID, dict[str, Any]]]:
    async with sessions() as session:
        return await _stored(session, user_id), await _tokens(session, user_id)


@pytest.mark.parametrize("write", WRITES.values(), ids=WRITES)
async def test_a_write_is_invisible_until_the_caller_commits(
    sessions: Sessions, account: uuid.UUID, write: Write
) -> None:
    before = await _committed(sessions, account)

    async with sessions() as session:
        await write(AuthRepository(session), account)
        assert await _committed(sessions, account) == before  # another connection: unchanged

        await session.commit()

    assert await _committed(sessions, account) != before


@pytest.mark.parametrize("write", WRITES.values(), ids=WRITES)
async def test_a_rolled_back_write_leaves_nothing(
    sessions: Sessions, account: uuid.UUID, write: Write
) -> None:
    before = await _committed(sessions, account)

    async with sessions() as session:
        await write(AuthRepository(session), account)
        await session.rollback()

    user, tokens = await _committed(sessions, account)
    assert (user, tokens) == before
    assert user["status"] is UserStatus.ACTIVE
    assert all(token["revoked_at"] is None for token in tokens.values())


async def _backend_pid(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.pg_backend_pid())) or 0)


async def _until_blocked(sessions: Sessions, waiter: int, holder: int) -> None:
    """Return once PostgreSQL reports ``waiter`` blocked by ``holder``'s lock.

    ``pg_blocking_pids`` reads the live lock table: the condition is the actual
    lock state, polled; the deadline only bounds a failure.
    """
    deadline = time.monotonic() + 10
    async with sessions() as observer:
        while True:
            blockers = await observer.scalar(select(func.pg_blocking_pids(waiter)))
            if holder in (blockers or []):
                return
            assert time.monotonic() < deadline, "the second statement never waited"
            await asyncio.sleep(0.01)


async def _behind_a_deletion(
    sessions: Sessions, user_id: uuid.UUID, write: Write, *, commit: bool
) -> object:
    """Hold a deletion request's row lock, start ``write`` in another transaction,
    wait until PostgreSQL shows it blocked on that lock, then end the first."""
    async with sessions() as holder, sessions() as waiter:
        assert await AuthRepository(holder).request_deletion(user_id, AT, PURGE) is not None
        holder_pid, waiter_pid = await _backend_pid(holder), await _backend_pid(waiter)
        pending = asyncio.create_task(write(AuthRepository(waiter), user_id))

        await _until_blocked(sessions, waiter_pid, holder_pid)
        assert not pending.done()
        if commit:
            await holder.commit()
        else:
            await holder.rollback()

        result = await pending
        await waiter.commit()
    return result


def _later_deletion(repo: AuthRepository, user_id: uuid.UUID) -> Coroutine[Any, Any, object]:
    return repo.request_deletion(user_id, LATER, LATER + timedelta(days=30))


@pytest.mark.parametrize(
    ("holder_commits", "kept"),
    [(True, (AT, PURGE)), (False, (LATER, LATER + timedelta(days=30)))],
    ids=["first-commits", "first-rolls-back"],
)
async def test_a_second_deletion_request_waits_for_the_first(
    sessions: Sessions, account: uuid.UUID, holder_commits: bool, kept: tuple[datetime, datetime]
) -> None:
    """After the first commits, the waiting request matches nothing and the first
    times stay; if the first rolls back, the waiting one goes ahead."""
    result = await _behind_a_deletion(sessions, account, _later_deletion, commit=holder_commits)

    assert (result is None) is holder_commits
    user, _ = await _committed(sessions, account)
    assert user["status"] is UserStatus.DELETION_REQUESTED
    assert (user["deletion_requested_at"], user["purge_after"]) == kept


async def test_a_profile_update_waiting_on_a_deletion_request_matches_nothing(
    sessions: Sessions, account: uuid.UUID
) -> None:
    """S8-D4: the update cannot land on an account that stopped being active."""
    before, _ = await _committed(sessions, account)

    result = await _behind_a_deletion(sessions, account, WRITES["update_profile"], commit=True)

    assert result is None
    user, _ = await _committed(sessions, account)
    for kept in ("display_name", "timezone_offset_minutes"):
        assert user[kept] == before[kept]
