"""Refresh-token rotation queries on PostgreSQL — ADR 0011 ("Refresh rotation and
reuse", B8, C11); Stage 6 plan.

Two groups run on the suite's own test database. Queries run inside a
transaction that is always rolled back (``session``). Locking and rollback run
across real, committed transactions, each on its own fresh user whose rows are
deleted afterwards. Tokens are synthetic rows; no JWT is involved.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, event, select, update
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.models.identity import RefreshToken, User
from app.repositories import auth_repo
from app.repositories.auth_repo import AuthRepository
from tests.database import factories

ISSUED = datetime(2026, 9, 30, 4, 5, 6, tzinfo=UTC)
EXPIRES = ISSUED + timedelta(days=30)
LATER = ISSUED + timedelta(hours=1)


@pytest.fixture
def repo(session: AsyncSession) -> AuthRepository:
    return AuthRepository(session)


async def _chain(
    session: AsyncSession, user_id: uuid.UUID, length: int, *, rotated: bool = True
) -> list[uuid.UUID]:
    """``length`` tokens linked by ``replaced_by``, oldest first.

    ``rotated``: a real family — every token but the last revoked at ``ISSUED``.
    Otherwise only linked, none revoked, so each step of a walk is visible.
    """
    repo = AuthRepository(session)
    jtis = [uuid.uuid4() for _ in range(length)]
    for jti in jtis:
        await repo.insert_refresh_token(
            user_id=user_id, jti=jti, issued_at=ISSUED, expires_at=EXPIRES, user_agent_hash=None
        )
    for current, successor in zip(jtis, jtis[1:], strict=False):
        if rotated:
            await repo.mark_rotated(current, successor, ISSUED)
        else:
            await session.execute(
                update(RefreshToken)
                .where(RefreshToken.jti == current)
                .values(replaced_by=successor)
            )
    return jtis


async def _revoked_at(session: AsyncSession, jtis: list[uuid.UUID]) -> list[datetime | None]:
    """Each token's ``revoked_at`` as the database holds it, in ``jtis`` order."""
    rows = await session.execute(
        select(RefreshToken.jti, RefreshToken.revoked_at).where(RefreshToken.jti.in_(jtis))
    )
    stored = {row.jti: row.revoked_at for row in rows}
    return [stored[jti] for jti in jtis]


@contextmanager
def _statements(db: AsyncConnection) -> Iterator[list[tuple[str, Any]]]:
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


async def _plan(db: AsyncConnection, statement: str, parameters: Any) -> str:
    """The plan PostgreSQL would use, with sequential scans off (tiny tables)."""
    await db.exec_driver_sql("SET LOCAL enable_seqscan = off")
    rows = await db.exec_driver_sql("EXPLAIN " + statement, parameters)
    return " ".join(row[0] for row in rows)


# ------------------------------------------------------------- the lock


async def test_the_lock_returns_the_row_or_none(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    (jti,) = await _chain(session, user.id, 1)

    row = await repo.lock_refresh_token(jti)

    assert row is not None
    assert (row.jti, row.user_id, row.issued_at, row.expires_at) == (jti, user.id, ISSUED, EXPIRES)
    assert (row.revoked_at, row.replaced_by) == (None, None)
    assert await repo.lock_refresh_token(uuid.uuid4()) is None


async def test_the_lock_is_one_select_for_update_on_uq_refresh_token_jti(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    (jti,) = await _chain(session, user.id, 1)

    with _statements(db) as seen:
        await repo.lock_refresh_token(jti)

    ((statement, parameters),) = seen
    assert statement.rstrip().endswith("FOR UPDATE")
    plan = await _plan(db, statement, parameters)
    assert "LockRows" in plan
    assert "using uq_refresh_token_jti" in plan


# ------------------------------------------------------- user by id


async def test_find_user_by_id_is_one_primary_key_lookup(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository
) -> None:
    user = await factories.user(session)

    with _statements(db) as seen:
        found = await repo.find_user_by_id(user.id)

    assert found is not None
    assert (found.id, found.email) == (user.id, user.email)
    ((statement, parameters),) = seen
    assert "using pk_user" in await _plan(db, statement, parameters)
    assert await repo.find_user_by_id(uuid.uuid4()) is None


# ------------------------------------------------------------ rotation


async def test_mark_rotated_revokes_that_token_and_names_its_successor(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    used, other = await _chain(session, user.id, 2, rotated=False)
    successor = uuid.uuid4()

    await repo.mark_rotated(used, successor, LATER)

    rows = await session.execute(
        select(RefreshToken.jti, RefreshToken.revoked_at, RefreshToken.replaced_by).where(
            RefreshToken.jti.in_([used, other])
        )
    )
    stored = {row.jti: (row.revoked_at, row.replaced_by) for row in rows}
    assert stored[used] == (LATER, successor)
    assert stored[other] == (None, None)  # it keeps its earlier link untouched


# ---------------------------------------------------- family revocation


async def test_a_family_is_revoked_forward_from_the_reused_token(
    session: AsyncSession, repo: AuthRepository
) -> None:
    """R1..R4 were rotated; R5 is live. Reusing R1 revokes what is still live: R5."""
    user = await factories.user(session)
    family = await _chain(session, user.id, 5)

    revoked = await repo.revoke_chain_from(family[0], LATER)

    assert revoked == 1
    assert await _revoked_at(session, family) == [ISSUED, ISSUED, ISSUED, ISSUED, LATER]


async def test_the_walk_starts_at_the_given_token_and_never_goes_back(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    chain = await _chain(session, user.id, 5, rotated=False)

    revoked = await repo.revoke_chain_from(chain[2], LATER)

    assert revoked == 3
    assert await _revoked_at(session, chain) == [None, None, LATER, LATER, LATER]


async def test_revoking_twice_changes_nothing_the_second_time(
    session: AsyncSession, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    chain = await _chain(session, user.id, 5, rotated=False)

    first = await repo.revoke_chain_from(chain[0], LATER)
    second = await repo.revoke_chain_from(chain[0], LATER + timedelta(hours=1))

    assert (first, second) == (5, 0)
    assert await _revoked_at(session, chain) == [LATER] * 5  # the first time is kept


async def test_the_walk_stops_at_the_depth_limit(
    session: AsyncSession, repo: AuthRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real limit is 50,000 links; lowered here so its edge is visible."""
    assert auth_repo.REVOCATION_DEPTH_LIMIT == 50_000
    monkeypatch.setattr(auth_repo, "REVOCATION_DEPTH_LIMIT", 2)
    user = await factories.user(session)
    chain = await _chain(session, user.id, 5, rotated=False)

    revoked = await repo.revoke_chain_from(chain[0], LATER)

    assert revoked == 3  # the start and two links after it
    assert await _revoked_at(session, chain) == [LATER, LATER, LATER, None, None]


async def test_other_families_are_untouched(session: AsyncSession, repo: AuthRepository) -> None:
    owner, stranger = await factories.user(session), await factories.user(session)
    reused = await _chain(session, owner.id, 3, rotated=False)
    sibling = await _chain(session, owner.id, 3, rotated=False)  # same user, another sign-in
    foreign = await _chain(session, stranger.id, 3, rotated=False)

    await repo.revoke_chain_from(reused[0], LATER)

    assert await _revoked_at(session, reused) == [LATER] * 3
    assert await _revoked_at(session, sibling) == [None] * 3
    assert await _revoked_at(session, foreign) == [None] * 3


async def test_an_unknown_token_revokes_nothing(
    session: AsyncSession, repo: AuthRepository
) -> None:
    assert await repo.revoke_chain_from(uuid.uuid4(), LATER) == 0


async def test_the_walk_follows_uq_refresh_token_jti(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository
) -> None:
    user = await factories.user(session)
    chain = await _chain(session, user.id, 3)

    with _statements(db) as seen:
        await repo.revoke_chain_from(chain[0], LATER)

    ((statement, parameters),) = seen
    assert statement.startswith("WITH RECURSIVE chain")
    assert "using uq_refresh_token_jti" in await _plan(db, statement, parameters)


async def test_no_query_commits_or_rolls_back(session: AsyncSession, repo: AuthRepository) -> None:
    ended: list[str] = []
    for name in ("after_commit", "after_rollback", "after_soft_rollback"):
        event.listen(session.sync_session, name, lambda *_, name=name: ended.append(name))
    user = await factories.user(session)
    chain = await _chain(session, user.id, 3, rotated=False)

    await repo.lock_refresh_token(chain[0])
    await repo.find_user_by_id(user.id)
    await repo.mark_rotated(chain[0], chain[1], LATER)
    await repo.revoke_chain_from(chain[0], LATER)

    assert ended == []
    assert session.in_transaction()


# ----------------------------------------------- real, committed transactions


@pytest.fixture
async def sessions(migrated_url: SecretStr) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        migrated_url.get_secret_value(), pool_size=4, max_overflow=0, hide_parameters=True
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.fixture
async def committed_user(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[uuid.UUID]:
    """A committed user; afterwards it is deleted, and its tokens with it."""
    async with sessions() as session:
        user = await factories.user(session)
        await session.commit()
    yield user.id
    async with sessions() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()


async def _committed_chain(
    sessions: async_sessionmaker[AsyncSession], user_id: uuid.UUID, length: int
) -> list[uuid.UUID]:
    async with sessions() as session:
        chain = await _chain(session, user_id, length, rotated=False)
        await session.commit()
    return chain


async def _committed_revoked_at(
    sessions: async_sessionmaker[AsyncSession], jtis: list[uuid.UUID]
) -> list[datetime | None]:
    async with sessions() as session:
        return await _revoked_at(session, jtis)


async def test_a_second_lock_waits_for_the_first_then_sees_the_rotation(
    sessions: async_sessionmaker[AsyncSession], committed_user: uuid.UUID
) -> None:
    (jti,) = await _committed_chain(sessions, committed_user, 1)
    successor = uuid.uuid4()

    async with sessions() as first, sessions() as second:
        assert await AuthRepository(first).lock_refresh_token(jti) is not None
        waiting = asyncio.create_task(AuthRepository(second).lock_refresh_token(jti))
        await asyncio.sleep(0.3)
        assert not waiting.done()  # blocked by the first transaction's row lock

        await AuthRepository(first).mark_rotated(jti, successor, LATER)
        await first.commit()

        row = await waiting
        assert row is not None
        assert (row.revoked_at, row.replaced_by) == (LATER, successor)  # read after the wait


async def test_a_second_lock_proceeds_on_the_original_row_after_a_rollback(
    sessions: async_sessionmaker[AsyncSession], committed_user: uuid.UUID
) -> None:
    (jti,) = await _committed_chain(sessions, committed_user, 1)

    async with sessions() as first, sessions() as second:
        await AuthRepository(first).lock_refresh_token(jti)
        await AuthRepository(first).mark_rotated(jti, uuid.uuid4(), LATER)
        waiting = asyncio.create_task(AuthRepository(second).lock_refresh_token(jti))
        await asyncio.sleep(0.3)
        assert not waiting.done()

        await first.rollback()

        row = await waiting
        assert row is not None
        assert (row.revoked_at, row.replaced_by) == (None, None)


async def test_locks_on_different_families_do_not_wait(
    sessions: async_sessionmaker[AsyncSession], committed_user: uuid.UUID
) -> None:
    (one,) = await _committed_chain(sessions, committed_user, 1)
    (another,) = await _committed_chain(sessions, committed_user, 1)

    async with sessions() as first, sessions() as second:
        await AuthRepository(first).lock_refresh_token(one)
        row = await asyncio.wait_for(AuthRepository(second).lock_refresh_token(another), 2)

        assert row is not None


async def test_a_revocation_is_undone_by_a_rollback_and_kept_by_a_commit(
    sessions: async_sessionmaker[AsyncSession], committed_user: uuid.UUID
) -> None:
    chain = await _committed_chain(sessions, committed_user, 4)

    async with sessions() as session:
        assert await AuthRepository(session).revoke_chain_from(chain[0], LATER) == 4
        assert await _committed_revoked_at(sessions, chain) == [None] * 4  # not yet visible
        await session.rollback()
    assert await _committed_revoked_at(sessions, chain) == [None] * 4

    async with sessions() as session:
        await AuthRepository(session).revoke_chain_from(chain[0], LATER)
        await session.commit()
    assert await _committed_revoked_at(sessions, chain) == [LATER] * 4
