"""Authentication use cases — ADR 0011 (K1, K3, C9); Stage 5 decisions S5-D2,
S5-D3, S5-D8 and corrections C1, C2.

The service owns the request's transaction: it commits once, when the work has
succeeded (S5-D2). Any failure before that ends the session uncommitted, so
nothing is written. The rate limit is applied by the route before the service
is called (S5-D1).

Registration (S5-D3, C2):

1. ``email_taken`` answers the common duplicate cheaply: 409 before any Argon2
   work.
2. Otherwise the password is hashed and ``insert_user_unless_email_taken``
   decides. Its unique constraint is the only concurrency guarantee: a request
   that lost a race after the check gets no row and the same 409.

The email is the validated, trimmed value with its casing as submitted (C1).
Registration records no ``user_id_hash`` (S5-D8) and issues no token.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.passwords import PasswordHasher
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from app.schemas.auth import RegisterRequest, UserProfile


def _profile(user: User) -> UserProfile:
    """The public profile. A NULL offset — never written by the application
    (ADR 0011, C9) — fails validation instead of being read as 0."""
    return UserProfile.model_validate(
        {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "timezone_offset_minutes": user.timezone_offset_minutes,
            "created_at": user.created_at,
        }
    )


class AuthService:
    """Registration, within one database session and transaction."""

    def __init__(self, session: AsyncSession, passwords: PasswordHasher) -> None:
        self._session = session
        self._repo = AuthRepository(session)
        self._passwords = passwords

    async def register(self, request: RegisterRequest) -> UserProfile:
        """Create the account, or raise 409 if the email is taken in any casing."""
        if await self._repo.email_taken(request.email):
            raise AppError(ErrorCode.CONFLICT_EMAIL_ALREADY_REGISTERED)
        password_hash = await self._passwords.hash(request.password.get_secret_value())
        user = await self._repo.insert_user_unless_email_taken(
            email=request.email, password_hash=password_hash, display_name=request.display_name
        )
        if user is None:  # a concurrent request took the email after the check
            raise AppError(ErrorCode.CONFLICT_EMAIL_ALREADY_REGISTERED)
        await self._session.commit()
        return _profile(user)
