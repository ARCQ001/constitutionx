"""The authentication repository on PostgreSQL — ADR 0011 (K1, C9, C11); Stage 5
decisions S5-D2, S5-D3, S5-D10 and corrections C1, C2.

Runs on the suite's own test database inside a transaction that is always
rolled back (``session``). Emails, hashes and tokens are synthetic. Committed
transactions and races are in ``test_auth_repo_transactions.py``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from tests.database import factories
from tests.database.factories import PLACEHOLDER_HASH

EMAIL = "Reader@Example.ORG"
CASINGS = ["Reader@Example.ORG", "reader@example.org", "READER@EXAMPLE.ORG", "rEaDeR@eXaMpLe.OrG"]
ISSUED = datetime(2026, 9, 30, 4, 5, 6, tzinfo=UTC)


@pytest.fixture
def repo(session: AsyncSession) -> AuthRepository:
    return AuthRepository(session)


async def _account(session: AsyncSession, email: str | None = None) -> User:
    return await factories.add(
        session,
        User(
            email=email or f"{factories.unique('reader')}@example.test",
            password_hash=PLACEHOLDER_HASH,
            status=UserStatus.ACTIVE,
        ),
    )


async def _rows(session: AsyncSession, email: str) -> int:
    count = await session.scalar(select(func.count()).select_from(User).where(User.email == email))
    return int(count or 0)


@contextmanager
def _statements(db: AsyncConnection) -> Iterator[list[tuple[str, Any]]]:
    """Every statement sent on ``db`` while the block runs, with its parameters."""
    seen: list[tuple[str, Any]] = []
    connection = db.sync_connection
    assert connection is not None

    def capture(*args: Any) -> None:
        _conn, _cursor, statement, parameters = args[:4]
        seen.append((statement, parameters))

    event.listen(connection, "before_cursor_execute", capture)
    try:
        yield seen
    finally:
        event.remove(connection, "before_cursor_execute", capture)


# ----------------------------------------------------- email_taken / lookup


@pytest.mark.parametrize("casing", CASINGS)
async def test_email_taken_matches_the_account_in_any_casing(
    session: AsyncSession, repo: AuthRepository, casing: str
) -> None:
    await _account(session, EMAIL)

    assert await repo.email_taken(casing)
    assert not await repo.email_taken("someone.else@example.org")


@pytest.mark.parametrize("casing", CASINGS)
async def test_find_user_by_email_returns_the_account_in_any_casing(
    session: AsyncSession, repo: AuthRepository, casing: str
) -> None:
    account = await _account(session, EMAIL)

    found = await repo.find_user_by_email(casing)

    assert found is not None
    assert found.id == account.id
    assert found.email == EMAIL  # stored casing, not the casing looked up
    assert (found.password_hash, found.status) == (PLACEHOLDER_HASH, UserStatus.ACTIVE)
    assert found.created_at is not None


async def test_an_unknown_email_is_neither_taken_nor_found(repo: AuthRepository) -> None:
    unknown = f"{factories.unique('nobody')}@example.test"

    assert not await repo.email_taken(unknown)
    assert await repo.find_user_by_email(unknown) is None


LOOKUPS: dict[str, Callable[[AuthRepository, str], Awaitable[object]]] = {
    "email_taken": lambda repo, email: repo.email_taken(email),
    "find_user_by_email": lambda repo, email: repo.find_user_by_email(email),
}


@pytest.mark.parametrize("lookup", LOOKUPS.values(), ids=LOOKUPS)
async def test_each_lookup_is_one_citext_query_served_by_uq_user_email(
    session: AsyncSession,
    db: AsyncConnection,
    repo: AuthRepository,
    lookup: Callable[[AuthRepository, str], Awaitable[object]],
) -> None:
    await _account(session, EMAIL)

    with _statements(db) as seen:
        await lookup(repo, "reader@example.org")

    ((statement, parameters),) = seen  # exactly one query
    assert "lower(" not in statement.lower()  # the database's CITEXT equality, nothing else
    # A one-row table is cheapest to scan; with scans off, the plan shows the path used.
    await db.exec_driver_sql("SET LOCAL enable_seqscan = off")
    plan = " ".join(row[0] for row in await db.exec_driver_sql("EXPLAIN " + statement, parameters))
    assert "using uq_user_email" in plan
    assert "::citext" in plan


async def test_email_taken_reads_no_column_of_the_account(
    session: AsyncSession, db: AsyncConnection, repo: AuthRepository
) -> None:
    await _account(session, EMAIL)

    with _statements(db) as seen:
        await repo.email_taken(EMAIL)

    ((statement, _),) = seen
    assert "EXISTS" in statement
    for column in ("password_hash", "display_name", "status", "last_login_at"):
        assert column not in statement


# ---------------------------------------------------- insert_user_unless_…


async def test_a_new_email_is_inserted_with_the_approved_values(
    session: AsyncSession, repo: AuthRepository
) -> None:
    email = f"New.{factories.unique('Reader')}@Example.ORG"

    created = await repo.insert_user_unless_email_taken(
        email=email, password_hash=PLACEHOLDER_HASH, display_name="Asha"
    )

    assert created is not None
    assert created.email == email  # exactly as supplied: casing kept
    assert (created.password_hash, created.display_name) == (PLACEHOLDER_HASH, "Asha")
    assert created.timezone_offset_minutes == 0
    assert created.status is UserStatus.ACTIVE
    assert created.id.version == 4
    assert created.created_at is not None
    assert created.last_login_at is None
    assert await _rows(session, email) == 1


async def test_the_display_name_may_be_null(repo: AuthRepository) -> None:
    created = await repo.insert_user_unless_email_taken(
        email=f"{factories.unique('reader')}@example.test",
        password_hash=PLACEHOLDER_HASH,
        display_name=None,
    )

    assert created is not None
    assert created.display_name is None


@pytest.mark.parametrize("casing", CASINGS)
async def test_a_taken_email_in_any_casing_inserts_nothing(
    session: AsyncSession, repo: AuthRepository, casing: str
) -> None:
    await _account(session, EMAIL)

    duplicate = await repo.insert_user_unless_email_taken(
        email=casing, password_hash="other-" + PLACEHOLDER_HASH, display_name="Other"
    )

    assert duplicate is None  # no IntegrityError escaped
    assert await _rows(session, EMAIL) == 1
    stored = await repo.find_user_by_email(EMAIL)  # the transaction is still usable
    assert stored is not None
    assert (stored.email, stored.password_hash) == (EMAIL, PLACEHOLDER_HASH)


async def test_the_insert_is_decided_by_uq_user_email(
    db: AsyncConnection, repo: AuthRepository
) -> None:
    with _statements(db) as seen:
        await repo.insert_user_unless_email_taken(
            email=f"{factories.unique('reader')}@example.test",
            password_hash=PLACEHOLDER_HASH,
            display_name=None,
        )

    statements = [statement for statement, _ in seen if statement.startswith("INSERT")]
    assert len(statements) == 1
    assert "ON CONFLICT ON CONSTRAINT uq_user_email DO NOTHING" in statements[0]
    assert "RETURNING" in statements[0]


# ------------------------------------------------------------ refresh token


async def test_a_refresh_token_is_recorded_with_every_approved_column(
    session: AsyncSession, repo: AuthRepository
) -> None:
    account = await _account(session)
    jti = uuid.uuid4()
    expires = ISSUED + timedelta(days=30)

    await repo.insert_refresh_token(
        user_id=account.id, jti=jti, issued_at=ISSUED, expires_at=expires, user_agent_hash="ab" * 32
    )

    row = (await session.execute(select(RefreshToken).where(RefreshToken.jti == jti))).scalar_one()
    assert (row.user_id, row.jti, row.issued_at, row.expires_at) == (
        account.id,
        jti,
        ISSUED,
        expires,
    )
    assert row.user_agent_hash == "ab" * 32
    assert (row.revoked_at, row.replaced_by) == (None, None)  # no rotation state


async def test_the_user_agent_hash_may_be_null(session: AsyncSession, repo: AuthRepository) -> None:
    account = await _account(session)
    jti = uuid.uuid4()

    await repo.insert_refresh_token(
        user_id=account.id, jti=jti, issued_at=ISSUED, expires_at=ISSUED, user_agent_hash=None
    )

    stored = await session.scalar(
        select(RefreshToken.user_agent_hash).where(RefreshToken.jti == jti)
    )
    assert stored is None


async def test_a_duplicate_jti_is_refused_by_its_unique_constraint(
    session: AsyncSession, repo: AuthRepository
) -> None:
    account = await _account(session)
    jti = uuid.uuid4()
    await repo.insert_refresh_token(
        user_id=account.id, jti=jti, issued_at=ISSUED, expires_at=ISSUED, user_agent_hash=None
    )

    with pytest.raises(IntegrityError) as caught:
        await repo.insert_refresh_token(
            user_id=account.id, jti=jti, issued_at=ISSUED, expires_at=ISSUED, user_agent_hash=None
        )

    assert "uq_refresh_token_jti" in str(caught.value)


# ------------------------------------------------ last login / password hash


async def _snapshot(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    columns = [
        User.email,
        User.password_hash,
        User.display_name,
        User.timezone_offset_minutes,
        User.status,
        User.deletion_requested_at,
        User.purge_after,
        User.last_login_at,
        User.created_at,
    ]
    row = (await session.execute(select(*columns).where(User.id == user_id))).one()
    return dict(row._mapping)


async def test_set_last_login_changes_only_that_users_last_login(
    session: AsyncSession, repo: AuthRepository
) -> None:
    target, bystander = await _account(session), await _account(session)
    target_before = await _snapshot(session, target.id)
    bystander_before = await _snapshot(session, bystander.id)

    await repo.set_last_login(target.id, ISSUED)

    assert await _snapshot(session, target.id) == {**target_before, "last_login_at": ISSUED}
    assert await _snapshot(session, bystander.id) == bystander_before


async def test_replace_password_hash_changes_only_that_users_hash(
    session: AsyncSession, repo: AuthRepository
) -> None:
    target, bystander = await _account(session), await _account(session)
    target_before = await _snapshot(session, target.id)
    bystander_before = await _snapshot(session, bystander.id)
    fresh = "rehashed-" + factories.unique("hash")

    await repo.replace_password_hash(target.id, fresh)

    assert await _snapshot(session, target.id) == {**target_before, "password_hash": fresh}
    assert await _snapshot(session, bystander.id) == bystander_before


# ---------------------------------------------------- no commit, no logging


async def test_no_repository_call_commits_or_rolls_back(
    session: AsyncSession, repo: AuthRepository
) -> None:
    ended: list[str] = []
    for name in ("after_commit", "after_rollback", "after_soft_rollback"):
        event.listen(session.sync_session, name, lambda *_, name=name: ended.append(name))
    account = await _account(session, EMAIL)

    await repo.email_taken(EMAIL)
    await repo.find_user_by_email(EMAIL)
    await repo.insert_user_unless_email_taken(
        email=EMAIL, password_hash=PLACEHOLDER_HASH, display_name=None
    )
    await repo.insert_refresh_token(
        user_id=account.id,
        jti=uuid.uuid4(),
        issued_at=ISSUED,
        expires_at=ISSUED,
        user_agent_hash=None,
    )
    await repo.set_last_login(account.id, ISSUED)
    await repo.replace_password_hash(account.id, factories.unique("hash"))

    assert ended == []
    assert session.in_transaction()


async def test_a_hash_never_reaches_a_log_record(
    session: AsyncSession, repo: AuthRepository, caplog: pytest.LogCaptureFixture
) -> None:
    """Nothing logged while the repository writes a hash carries that hash."""
    sentinel = "argon2-sentinel-" + factories.unique("hash")
    account = await _account(session)

    with caplog.at_level(logging.DEBUG):
        await repo.replace_password_hash(account.id, sentinel)
        await repo.insert_user_unless_email_taken(
            email=f"{factories.unique('reader')}@example.test",
            password_hash=sentinel,
            display_name=None,
        )

    for record in caplog.records:
        assert sentinel not in record.getMessage()
        assert sentinel not in repr(record.args)
