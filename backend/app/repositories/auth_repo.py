"""Authentication data access — §7.2; ADR 0011 (K1, C9, C11, "Refresh rotation
and reuse"); Stage 5 decisions S5-D2, S5-D3, S5-D10 and corrections C1, C2.

Database access only: no hashing, no tokens, no HTTP errors, no logging and no
commit. The caller — the authentication service — owns the transaction and
commits once (S5-D2), so every write here joins it.

Emails are compared the way the database compares them. ``user.email`` is
CITEXT and the bound value takes the column's type, so equality is
case-insensitive and is served by ``uq_user_email`` (C11). Nothing here
lower-cases, casefolds or otherwise normalises an email (C1).

The unique constraint alone decides a registration race (S5-D3, C2):
``insert_user_unless_email_taken`` is ``INSERT ... ON CONFLICT ON CONSTRAINT
uq_user_email DO NOTHING RETURNING``, so a request that loses the race gets no
row and no IntegrityError. ``email_taken`` is only a cheap early answer for the
common case, and nothing depends on it for correctness.

Refresh rotation (ADR 0011): ``lock_refresh_token`` locks the presented
token's row (``SELECT ... FOR UPDATE`` on ``uq_refresh_token_jti``), so two
requests with one token are serialised; ``mark_rotated`` records the
successor in ``replaced_by``; and ``revoke_chain_from`` revokes a family by
following ``replaced_by`` forward, at most ``REVOCATION_DEPTH_LIMIT`` links,
with one recursive query. There is no family column (B8): the chain is the
family.

Account changes (ADR 0011 K1, D5, D7; Stage 8 S8-D4, S8-D7): a profile update
and a deletion request are each one ``UPDATE ... WHERE id = :id AND status =
'active' RETURNING`` on the primary key. The status condition makes each
atomic with the account's state: an account that is not active — or stops
being so while the statement waits for the row lock — matches no row, and the
caller gets None. The lock is held until the caller's transaction ends, so a
second deletion request waits, then matches nothing. A user's refresh tokens
are revoked together through ``ix_refresh_token_user_id_expires_at`` (C11).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import Integer, Select, exists, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User

#: The constraint that makes an email unique, case-insensitively (migration 0001).
USER_EMAIL_CONSTRAINT = "uq_user_email"

#: How many ``replaced_by`` links a family revocation follows (ADR 0011). The
#: chain is bounded anyway by the absolute lifetime and the refresh limit.
REVOCATION_DEPTH_LIMIT = 50_000

#: The only columns a profile update may write (K1); anything else is refused.
PROFILE_FIELDS = frozenset({"display_name", "timezone_offset_minutes"})


def user_by_email(email: str, *, key_share: bool = False) -> Select[tuple[User]]:
    """The statement reading the account using ``email``; with ``key_share``,
    ``FOR KEY SHARE``. SQLAlchemy renders ``with_for_update(key_share=True)`` alone
    as ``FOR NO KEY UPDATE``, which a deletion request's update would wait on;
    ``read=True`` is what makes it the share lock."""
    statement = select(User).where(User.email == email)
    return statement.with_for_update(read=True, key_share=True) if key_share else statement


class AuthRepository:
    """User and refresh-token queries, inside the caller's session and transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def email_taken(self, email: str) -> bool:
        """Whether an account uses ``email`` in any casing. Reads no column of it."""
        taken = await self._session.scalar(select(exists().where(User.email == email)))
        return bool(taken)

    async def find_user_by_email(self, email: str, *, key_share: bool = False) -> User | None:
        """The account using ``email`` in any casing, or None.

        With ``key_share`` the row is also locked ``FOR KEY SHARE`` until the
        caller's transaction ends: a sign-in holds it from reading the account
        to committing its session. That lock conflicts only with ``FOR UPDATE``
        — taken by a restoration — so a restoration waits for every sign-in
        already under way, while sign-ins, profile writes and deletion requests
        (``FOR NO KEY UPDATE``) do not wait on each other.
        """
        result = await self._session.execute(user_by_email(email, key_share=key_share))
        return result.scalar_one_or_none()

    async def insert_user_unless_email_taken(
        self, *, email: str, password_hash: str, display_name: str | None
    ) -> User | None:
        """The new account, or None if the email is taken — also when taken by a
        concurrent request after any earlier check.

        Writes ``status`` and ``timezone_offset_minutes`` explicitly (ADR 0011,
        K1 and C9) rather than relying on the column defaults.
        """
        statement = (
            insert(User)
            .values(
                email=email,
                password_hash=password_hash,
                display_name=display_name,
                timezone_offset_minutes=0,
                status=UserStatus.ACTIVE,
            )
            .on_conflict_do_nothing(constraint=USER_EMAIL_CONSTRAINT)
            .returning(User)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def insert_refresh_token(
        self,
        *,
        user_id: uuid.UUID,
        jti: uuid.UUID,
        issued_at: datetime,
        expires_at: datetime,
        user_agent_hash: str | None,
    ) -> None:
        """Record a newly issued refresh token; ``issued_at`` and ``expires_at`` always set (C9)."""
        await self._session.execute(
            insert(RefreshToken).values(
                user_id=user_id,
                jti=jti,
                issued_at=issued_at,
                expires_at=expires_at,
                user_agent_hash=user_agent_hash,
            )
        )

    async def set_last_login(self, user_id: uuid.UUID, at: datetime) -> None:
        await self._session.execute(update(User).where(User.id == user_id).values(last_login_at=at))

    async def replace_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        """Store a hash made with the current parameters, after a successful verification."""
        await self._session.execute(
            update(User).where(User.id == user_id).values(password_hash=password_hash)
        )

    async def lock_refresh_token(self, jti: uuid.UUID) -> RefreshToken | None:
        """The token's row, locked until the caller's transaction ends; None if unknown.

        A second request for the same row waits here, then reads the row as the
        first one left it (``populate_existing``), so a completed rotation is seen.
        """
        statement = (
            select(RefreshToken)
            .where(RefreshToken.jti == jti)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def find_user_by_id(self, user_id: uuid.UUID) -> User | None:
        result = await self._session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def mark_rotated(
        self, jti: uuid.UUID, successor_jti: uuid.UUID, revoked_at: datetime
    ) -> None:
        """Revoke the token that was used and record its successor (ADR 0011)."""
        await self._session.execute(
            update(RefreshToken)
            .where(RefreshToken.jti == jti)
            .values(revoked_at=revoked_at, replaced_by=successor_jti)
        )

    async def revoke_chain_from(self, jti: uuid.UUID, revoked_at: datetime) -> int:
        """Revoke the token ``jti`` and every successor after it; return how many
        rows were revoked now.

        Follows ``replaced_by`` forward only, on the unique ``jti`` index, for at
        most ``REVOCATION_DEPTH_LIMIT`` links. Rows already revoked keep their
        time, so a second call changes nothing; other families are untouched.
        """
        start = (
            select(
                RefreshToken.jti,
                RefreshToken.replaced_by,
                literal(0, Integer).label("depth"),
            )
            .where(RefreshToken.jti == jti)
            .cte("chain", recursive=True)
        )
        successor = aliased(RefreshToken)
        chain = start.union_all(
            select(successor.jti, successor.replaced_by, start.c.depth + 1)
            .join(start, successor.jti == start.c.replaced_by)
            .where(start.c.depth < REVOCATION_DEPTH_LIMIT)
        )
        statement = (
            update(RefreshToken)
            .where(
                RefreshToken.jti.in_(select(chain.c.jti)),
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
            .returning(RefreshToken.id)
            # Rows already loaded in the session are not refreshed: a revoked
            # family is answered with 401 and not read again in that request.
            .execution_options(synchronize_session=False)
        )
        return len((await self._session.execute(statement)).all())

    async def update_profile(self, user_id: uuid.UUID, values: Mapping[str, object]) -> User | None:
        """The active account with ``values`` written, or None if no active
        account has this id; nothing is written then.

        ``values`` holds only the fields to change, from ``PROFILE_FIELDS``; any
        other name, or none at all, is a programming error. ``updated_at``
        advances through the column's own ``onupdate``.
        """
        if not values or not values.keys() <= PROFILE_FIELDS:
            raise ValueError("update_profile writes only display_name and timezone_offset_minutes")
        statement = (
            update(User)
            .where(User.id == user_id, User.status == UserStatus.ACTIVE)
            .values(dict(values))
            .returning(User)
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def request_deletion(
        self, user_id: uuid.UUID, at: datetime, purge_after: datetime
    ) -> User | None:
        """Mark the active account ``deletion_requested`` with both times (D7),
        or return None if no active account has this id — so an earlier
        request's times are never overwritten. The row stays locked until the
        caller's transaction ends."""
        statement = (
            update(User)
            .where(User.id == user_id, User.status == UserStatus.ACTIVE)
            .values(
                status=UserStatus.DELETION_REQUESTED,
                deletion_requested_at=at,
                purge_after=purge_after,
            )
            .returning(User)
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def latest_session_issue(self, user_id: uuid.UUID) -> datetime | None:
        """When the account's most recent refresh token was issued, revoked or
        not; None if it has none. Every access token is issued with a refresh
        token, no later than it, so no access token of the account committed
        so far was issued after this."""
        return await self._session.scalar(
            select(func.max(RefreshToken.issued_at)).where(RefreshToken.user_id == user_id)
        )

    async def lock_user(self, user_id: uuid.UUID) -> User | None:
        """The account, read again and locked ``FOR UPDATE`` until the caller's
        transaction ends; None if it is gone. A purge or another restoration
        holding the lock is waited for, and what it left is what is returned."""
        statement = (
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def cancel_deletion(self, user_id: uuid.UUID, now: datetime) -> User | None:
        """Restore an account whose deletion is pending and whose ``purge_after``
        is still after ``now`` (§47.1): status ``active``, both deletion times
        cleared. Returns None, writing nothing, for any other account — already
        active, disabled, past its deadline, or gone. The row stays locked until
        the caller's transaction ends, so a purge that locks it first is waited
        for, and the condition is checked again against what it left."""
        statement = (
            update(User)
            .where(
                User.id == user_id,
                User.status == UserStatus.DELETION_REQUESTED,
                User.purge_after > now,
            )
            .values(status=UserStatus.ACTIVE, deletion_requested_at=None, purge_after=None)
            .returning(User)
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def revoke_refresh_tokens_of(self, user_id: uuid.UUID, at: datetime) -> int:
        """Revoke every live refresh token of the user; return how many were
        revoked now. Tokens already revoked keep their time and successor."""
        statement = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=at)
            .returning(RefreshToken.id)
            # As for a family: the revoked tokens are not read again in the request.
            .execution_options(synchronize_session=False)
        )
        return len((await self._session.execute(statement)).all())
