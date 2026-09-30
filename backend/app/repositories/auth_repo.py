"""Authentication data access — §7.2; ADR 0011 (K1, C9, C11); Stage 5 decisions
S5-D2, S5-D3, S5-D10 and corrections C1, C2.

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
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User

#: The constraint that makes an email unique, case-insensitively (migration 0001).
USER_EMAIL_CONSTRAINT = "uq_user_email"


class AuthRepository:
    """User and refresh-token queries, inside the caller's session and transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def email_taken(self, email: str) -> bool:
        """Whether an account uses ``email`` in any casing. Reads no column of it."""
        taken = await self._session.scalar(select(exists().where(User.email == email)))
        return bool(taken)

    async def find_user_by_email(self, email: str) -> User | None:
        """The account using ``email`` in any casing, or None."""
        result = await self._session.execute(select(User).where(User.email == email))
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
