"""Authentication use cases — ADR 0011 (K1, K2, K3, C9, D8); Stage 5 decisions
S5-D2, S5-D3, S5-D6 to S5-D8, S5-D10 and corrections C1, C2.

The service owns the request's transaction: it commits once, when the work has
succeeded (S5-D2). Any failure before that ends the session uncommitted, so
nothing is written. Rate limits are applied by the route before the service is
called (S5-D1). Emails are the validated, trimmed values with their casing as
submitted (C1).

Registration (S5-D3, C2): ``email_taken`` answers the common duplicate with 409
before any Argon2 work; otherwise the password is hashed and
``insert_user_unless_email_taken`` decides — its unique constraint is the only
concurrency guarantee. It records no ``user_id_hash`` and issues no token.

Login (REQ-SEC-008, S5-D7, S5-D8, S5-D10):

1. An unknown email gets a real Argon2 verification against the dummy hash
   and the same 401 as a wrong password, so neither the answer nor the work
   done says whether the account exists.
2. Only a correct password establishes identity: ``user_id_hash`` is recorded
   from then on, and only then is the account's status read. NULL is an
   integrity fault (D8): 500 and ``auth_integrity_fault``, never "active".
3. An active account gets an access and a refresh token. The refresh token's
   row, ``last_login_at`` and any rehash are written in one transaction, and
   the tokens leave only after it commits.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.request_context import record_user_id_hash
from app.core.tokens import TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import User
from app.repositories.auth_repo import AuthRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenPair, UserProfile

_log = logging.getLogger("app.auth")

#: What a correct password meets for an account that may not sign in (K2).
_REFUSED_STATUSES = {
    UserStatus.DISABLED: ErrorCode.FORBIDDEN_ACCOUNT_DISABLED,
    UserStatus.DELETION_REQUESTED: ErrorCode.FORBIDDEN_ACCOUNT_DELETION_PENDING,
}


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


def _utc(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _require_active(user: User) -> None:
    """Called only after a correct password, so no answer here reveals an account."""
    if user.status is None:
        _log.error("auth_integrity_fault", extra={"error_code": ErrorCode.INTERNAL_ERROR.value})
        raise AppError(ErrorCode.INTERNAL_ERROR)
    refusal = _REFUSED_STATUSES.get(user.status)
    if refusal is not None:
        raise AppError(refusal)


class AuthService:
    """Registration and login, within one database session and transaction."""

    def __init__(
        self,
        session: AsyncSession,
        passwords: PasswordHasher,
        tokens: TokenService,
        identifiers: IdentifierHasher,
    ) -> None:
        self._session = session
        self._repo = AuthRepository(session)
        self._passwords = passwords
        self._tokens = tokens
        self._identifiers = identifiers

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

    async def login(self, request: LoginRequest, *, user_agent: str | None) -> TokenPair:
        """A token pair for an active account; 401, 403 or 500 otherwise."""
        password = request.password.get_secret_value()
        user = await self._verified_user(request.email, password)
        record_user_id_hash(self._identifiers.user_id(user.id))
        _require_active(user)
        return await self._start_session(user, password, user_agent)

    async def _verified_user(self, email: str, password: str) -> User:
        """The account, if ``password`` is its password. One Argon2 verification either way."""
        user = await self._repo.find_user_by_email(email)
        if user is None:
            await self._passwords.verify_dummy(password)
            raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        if not await self._passwords.verify(user.password_hash, password):
            raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        return user

    async def _start_session(self, user: User, password: str, user_agent: str | None) -> TokenPair:
        access = self._tokens.issue(user.id, TokenType.ACCESS)
        refresh = self._tokens.issue(user.id, TokenType.REFRESH)
        signed_in_at = _utc(refresh.claims.iat)
        await self._repo.insert_refresh_token(
            user_id=user.id,
            jti=refresh.claims.jti,
            issued_at=signed_in_at,
            expires_at=_utc(refresh.claims.exp),
            user_agent_hash=self._identifiers.user_agent(user_agent),
        )
        await self._repo.set_last_login(user.id, signed_in_at)
        if self._passwords.needs_rehash(user.password_hash):
            await self._repo.replace_password_hash(user.id, await self._passwords.hash(password))
        await self._session.commit()
        return TokenPair(
            access_token=access.token,
            expires_in=access.claims.exp - access.claims.iat,
            refresh_token=refresh.token,
            refresh_expires_in=refresh.claims.exp - refresh.claims.iat,
        )
