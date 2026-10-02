"""The authentication repository across real, committed transactions — Stage 5
decisions S5-D2 and S5-D3, correction C2.

The unique constraint alone must decide a registration race, and every write
must wait for the caller's commit. These tests therefore commit for real, on
the suite's own test database, each with its own fresh email; the rows they
create are deleted afterwards and nothing else in the database is touched.
``email_taken`` is never called before an insert here: correctness must not
depend on it.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from tests.database.factories import PLACEHOLDER_HASH

ISSUED = datetime(2026, 9, 30, 4, 5, 6, tzinfo=UTC)
RACERS = 10


@pytest.fixture
async def sessions(migrated_url: SecretStr) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        migrated_url.get_secret_value(),
        pool_size=RACERS + 2,
        max_overflow=0,
        hide_parameters=True,
    )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.fixture
async def email(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[str]:
    """A fresh address; afterwards its row, in any casing, and its tokens are deleted."""
    address = f"Race.{uuid.uuid4().hex}@Example.ORG"
    yield address
    async with sessions() as session:
        await session.execute(delete(User).where(User.email == address))  # CITEXT; tokens cascade
        await session.commit()


async def _committed_rows(sessions: async_sessionmaker[AsyncSession], email: str) -> int:
    async with sessions() as session:
        count = await session.scalar(
            select(func.count()).select_from(User).where(User.email == email)
        )
    return int(count or 0)


async def _insert(session: AsyncSession, email: str) -> User | None:
    return await AuthRepository(session).insert_user_unless_email_taken(
        email=email, password_hash=PLACEHOLDER_HASH, display_name=None
    )


# ------------------------------------------------------------------ the race


async def test_ten_concurrent_inserts_leave_exactly_one_row(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    casings = [email, email.lower(), email.upper()]
    barrier = asyncio.Barrier(RACERS)

    async def attempt(index: int) -> bool:
        async with sessions() as session:
            await session.execute(select(1))  # hold a connection before the start
            await barrier.wait()
            created = await _insert(session, casings[index % len(casings)])
            await session.commit()
            return created is not None

    results = await asyncio.gather(*(attempt(i) for i in range(RACERS)))

    assert results.count(True) == 1
    assert results.count(False) == RACERS - 1
    assert await _committed_rows(sessions, email) == 1


async def test_a_losing_insert_waits_for_the_winner_then_gets_no_row(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with sessions() as winner, sessions() as loser:
        assert await _insert(winner, email) is not None  # not yet committed
        pending = asyncio.create_task(_insert(loser, email.upper()))
        await asyncio.sleep(0.3)
        assert not pending.done()  # blocked on the constraint by an uncommitted row

        await winner.commit()

        assert await pending is None
        await loser.commit()
    assert await _committed_rows(sessions, email) == 1


async def test_if_the_winner_rolls_back_the_waiting_insert_succeeds(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with sessions() as winner, sessions() as loser:
        assert await _insert(winner, email) is not None
        pending = asyncio.create_task(_insert(loser, email.lower()))
        await asyncio.sleep(0.3)

        await winner.rollback()

        created = await pending
        assert created is not None
        assert created.email == email.lower()
        await loser.commit()
    assert await _committed_rows(sessions, email) == 1


# ------------------------------------------------------ the caller commits


async def test_a_registration_is_invisible_until_the_caller_commits(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with sessions() as session, sessions() as observer:
        await _insert(session, email)
        assert not await AuthRepository(observer).email_taken(email)

        await session.commit()

        assert await AuthRepository(observer).email_taken(email)


async def _login_writes(session: AsyncSession, user_id: uuid.UUID, jti: uuid.UUID) -> None:
    repo = AuthRepository(session)
    await repo.insert_refresh_token(
        user_id=user_id,
        jti=jti,
        issued_at=ISSUED,
        expires_at=ISSUED + timedelta(days=30),
        user_agent_hash=None,
    )
    await repo.set_last_login(user_id, ISSUED)
    await repo.replace_password_hash(user_id, "rehashed-" + PLACEHOLDER_HASH)


async def _login_state(
    sessions: async_sessionmaker[AsyncSession], user_id: uuid.UUID, jti: uuid.UUID
) -> tuple[bool, datetime | None, str]:
    async with sessions() as session:
        token = await session.scalar(select(RefreshToken.id).where(RefreshToken.jti == jti))
        user = (
            await session.execute(
                select(User.last_login_at, User.password_hash).where(User.id == user_id)
            )
        ).one()
    return token is not None, user.last_login_at, user.password_hash


async def test_login_writes_become_visible_together_on_commit(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with sessions() as session:
        account = await _insert(session, email)
        assert account is not None
        await session.commit()
    jti = uuid.uuid4()

    async with sessions() as session:
        await _login_writes(session, account.id, jti)
        assert await _login_state(sessions, account.id, jti) == (False, None, PLACEHOLDER_HASH)

        await session.commit()

    assert await _login_state(sessions, account.id, jti) == (
        True,
        ISSUED,
        "rehashed-" + PLACEHOLDER_HASH,
    )


async def test_login_writes_roll_back_together(
    sessions: async_sessionmaker[AsyncSession], email: str
) -> None:
    async with sessions() as session:
        account = await _insert(session, email)
        assert account is not None
        await session.commit()
    jti = uuid.uuid4()

    async with sessions() as session:
        await _login_writes(session, account.id, jti)
        await session.rollback()

    assert await _login_state(sessions, account.id, jti) == (False, None, PLACEHOLDER_HASH)
