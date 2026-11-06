"""Authentication use cases — ADR 0011 (K1, K2, K3, C9, D4, D8, "Refresh rotation
and reuse"); Stage 5 decisions S5-D2, S5-D3, S5-D6 to S5-D8, S5-D10 and
corrections C1, C2; Stage 6 decisions S6-D2 to S6-D9.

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

Refresh (ADR 0011; S6-D2 to S6-D9): the route verifies the JWT through
``verify_refresh_token`` and applies the per-user limit before ``refresh``
touches the database. ``refresh`` locks the token's row: an unknown row or
another user's is ``AUTH_TOKEN_INVALID``; a row with a NULL time is an
integrity fault. A row revoked with a successor is **reuse** — the family is
revoked forward from it, committed and logged, and the answer is
``AUTH_SESSION_EXPIRED``, as for any other revoked row or an account that is
not active. Otherwise the successor inherits the family's absolute expiry
(D4); it is inserted and the used row revoked in one transaction, and the
tokens leave only after it commits.

Authentication (ADR 0011 "Authorization", D5, K2; Stage 7 S7-D2, S7-D5, S7-D6,
S7-D14): ``authenticate`` verifies an access token, refuses a denylisted one
before the database is read, loads the user, records ``user_id_hash`` and
requires an active account. Its result, a ``Principal``, is the only source of
identity for a protected request.

Logout (ADR 0011 K1; S7-D7 to S7-D9): a refresh token that does not verify
changes nothing but is no obstacle; one that names another user, or whose row
is another user's, is 403 with no state change. The principal's own token is
locked and revoked with every token after it, uncommitted; the access token
is then denylisted for the rest of its life, and only then is the revocation
committed. A failed denylist write therefore rolls the revocation back.

The account's own profile (ADR 0011 K1; Stage 8 S8-D2 to S8-D4): identity comes
from the principal alone. ``me`` reads the account again by id and requires it
to be active. ``update_profile`` writes only the fields the request sent, in one
statement that matches only an account still active; an account that stopped
being active since authentication is ``AUTH_SESSION_EXPIRED`` and nothing is
written. The response is built before the commit, so a stored value the
profile cannot carry (D8) fails the request with nothing kept.

Deletion request (ADR 0011 K1, B2, D6, D7; Stage 8 S8-D6 to S8-D11, S8-D14):
the route first takes ``account_email`` — the stored email, the subject of the
sign-in limit — and applies that limit, so every attempt counts before any
password work. ``request_deletion`` then verifies the password against the
account's own Argon2 hash, with no row lock held and no rehash. With one
``now``, it marks the account in one statement that matches only an account
still active, revokes every live refresh token, denylists the access token in
use, and only then commits; ``purge_after`` is ``PURGE_DELAY`` later. A wrong
password writes nothing; an account that stopped being active meanwhile is
``AUTH_SESSION_EXPIRED`` with nothing written; a failed denylist write rolls the
rest back.

Deletion cancelled (§47.1; ADR 0011 D5, D7): within the 30-day window the account
signs in again to restore itself, since the deletion request revoked every
session. ``cancel_deletion`` takes the sign-in credentials, after the route has
applied the sign-in limit, and verifies the password exactly as login does, so
an unknown email and a wrong password are the same 401 and no status is told
before a correct password.

It then locks the account row and only then reads the application clock — the
same clock that wrote ``purge_after`` — so the deadline is judged at the moment
the account can no longer change underneath: a request that waited on a lock
across the deadline is too late, and at ``purge_after`` itself it is too late.
With the lock held, in one transaction: the account is restored (status
``active``, both deletion times cleared); every refresh token still live is
revoked — the deletion's accepted residuals S8-D10 and S8-D16 could leave one,
harmless only while the account was not active; the new session's tokens are
issued; and, before the commit, every earlier access token of the account is
ended (``revoke_before_session``: every token issued at or before the later
of the new token's second and the latest refresh-token issue time of the
account, except the new token itself, kept one second plus the clock-skew
allowance past their expiry). PostgreSQL and Redis share no transaction:
the Redis write comes first, so a Redis failure leaves the account pending
(the transaction rolls back), and a failed commit after it leaves only a
boundary that ends tokens already unusable. ``auth_deletion_cancelled`` is
logged, with the request's ``user_id_hash``, once committed. An account that
is already active (a retry after a lost answer, say) is 409
``CONFLICT_INVALID_TRANSITION``, after which the client signs in; one past its
deadline stays 403 ``FORBIDDEN_ACCOUNT_DELETION_PENDING`` — still scheduled for
deletion, which is all that is known.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.denylist import AccessTokenDenylist
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.request_context import record_user_id_hash
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken, User
from app.repositories.auth_repo import AuthRepository
from app.schemas.auth import (
    CancelDeletionRequest,
    DeleteAccountRequest,
    DeletionRequested,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UpdateProfileRequest,
    UserProfile,
)

_log = logging.getLogger("app.auth")

#: How long after a deletion request the account is due for purging (§47.1, D7).
PURGE_DELAY = timedelta(days=30)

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


def _utcnow() -> datetime:
    return datetime.now(UTC)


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


def _integrity_fault(code: ErrorCode) -> AppError:
    """An unexpected NULL in auth data (D8): logged, and never read as valid."""
    _log.error("auth_integrity_fault", extra={"error_code": code.value})
    return AppError(code)


def _session_expiry(row: RefreshToken) -> datetime:
    """The family's absolute expiry; a row missing either time fails closed (D8)."""
    if row.issued_at is None or row.expires_at is None:
        raise _integrity_fault(ErrorCode.AUTH_SESSION_EXPIRED)
    return row.expires_at


def _require_active_session(user: User | None) -> User:
    """A session continues only for an active account (D5); nothing is changed.
    Returns the account it checked."""
    if user is None:  # gone; in a refresh, unreachable while the token row is locked
        raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
    if user.status is None:
        raise _integrity_fault(ErrorCode.INTERNAL_ERROR)
    if user.status is not UserStatus.ACTIVE:
        raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
    return user


@dataclass(frozen=True, slots=True)
class Principal:
    """Who a protected request is (ADR 0011, Authorization; S7-D2).

    Built only by ``AuthService.authenticate`` from verified access-token
    claims, which it keeps so the token can be denylisted without being
    parsed again. Nothing of it appears in a repr.
    """

    claims: TokenClaims = field(repr=False)

    @property
    def user_id(self) -> uuid.UUID:
        return self.claims.sub

    @property
    def access_jti(self) -> uuid.UUID:
        return self.claims.jti

    @property
    def access_exp(self) -> int:
        return self.claims.exp


class AuthService:
    """Registration, login, refresh and authentication, within one database
    session and transaction."""

    def __init__(
        self,
        session: AsyncSession,
        passwords: PasswordHasher,
        tokens: TokenService,
        identifiers: IdentifierHasher,
        denylist: AccessTokenDenylist,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._session = session
        self._clock = clock  # the application clock for the deletion window
        self._repo = AuthRepository(session)
        self._passwords = passwords
        self._tokens = tokens
        self._identifiers = identifiers
        self._denylist = denylist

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
        # FOR KEY SHARE from this read to the commit: a restoration waits for it.
        user = await self._verified_user(request.email, password, key_share=True)
        record_user_id_hash(self._identifiers.user_id(user.id))
        _require_active(user)
        return await self._start_session(user, password, user_agent)

    async def _verified_user(self, email: str, password: str, *, key_share: bool = False) -> User:
        """The account, if ``password`` is its password. One Argon2 verification either way."""
        user = await self._repo.find_user_by_email(email, key_share=key_share)
        if user is None:
            await self._passwords.verify_dummy(password)
            raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        if not await self._passwords.verify(user.password_hash, password):
            raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        return user

    async def _start_session(
        self,
        user: User,
        password: str,
        user_agent: str | None,
        *,
        deny_access_through: datetime | None = None,
    ) -> TokenPair:
        access = self._tokens.issue(user.id, TokenType.ACCESS)
        refresh = self._tokens.issue(user.id, TokenType.REFRESH)
        if deny_access_through is not None:  # before the commit: a failure rolls all back
            through = int(deny_access_through.timestamp())
            await self._denylist.revoke_before_session(user.id, access.claims, through)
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

    async def cancel_deletion(
        self, request: CancelDeletionRequest, *, user_agent: str | None
    ) -> TokenPair:
        """Restore a pending-deletion account within its window and sign it in
        (§47.1); 401, 403, 409, 500 or 503 otherwise, with nothing written."""
        password = request.password.get_secret_value()
        user = await self._verified_user(request.email, password)
        record_user_id_hash(self._identifiers.user_id(user.id))
        if user.status is None:
            raise _integrity_fault(ErrorCode.INTERNAL_ERROR)
        if user.status is UserStatus.ACTIVE:
            raise AppError(ErrorCode.CONFLICT_INVALID_TRANSITION)
        if user.status is UserStatus.DISABLED:
            raise AppError(ErrorCode.FORBIDDEN_ACCOUNT_DISABLED)
        if user.purge_after is None:
            raise _integrity_fault(ErrorCode.INTERNAL_ERROR)
        locked = await self._repo.lock_user(user.id)  # held to the commit
        if locked is None or locked.status is not UserStatus.DELETION_REQUESTED:
            raise await self._cancellation_refused(user.id)
        now = self._clock()  # read with the lock held: the deadline's instant
        restored = await self._repo.cancel_deletion(user.id, now)
        if restored is None:  # at or past purge_after
            raise await self._cancellation_refused(user.id)
        await self._repo.revoke_refresh_tokens_of(user.id, now)  # S8-D10, S8-D16
        # Every earlier session's access token was issued no later than its
        # refresh row; sign-ins under way finished before the lock was granted.
        latest = await self._repo.latest_session_issue(user.id)
        pair = await self._start_session(
            restored, password, user_agent, deny_access_through=latest or now
        )
        _log.info("auth_deletion_cancelled")  # committed; carries user_id_hash
        return pair

    async def _cancellation_refused(self, user_id: uuid.UUID) -> AppError:
        """Why restoring matched nothing, read again after the attempt."""
        user = await self._repo.find_user_by_id(user_id)
        if user is None:  # gone meanwhile: as if it never existed
            return AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        if user.status is UserStatus.ACTIVE:
            return AppError(ErrorCode.CONFLICT_INVALID_TRANSITION)
        if user.status is UserStatus.DELETION_REQUESTED:
            return AppError(ErrorCode.FORBIDDEN_ACCOUNT_DELETION_PENDING)  # past its window
        if user.status is UserStatus.DISABLED:
            return AppError(ErrorCode.FORBIDDEN_ACCOUNT_DISABLED)
        return _integrity_fault(ErrorCode.INTERNAL_ERROR)

    def verify_refresh_token(self, request: RefreshRequest) -> TokenClaims:
        """The presented refresh token's claims, or 401. Touches neither Redis nor PostgreSQL."""
        return self._tokens.verify(request.refresh_token.get_secret_value(), TokenType.REFRESH)

    async def refresh(self, claims: TokenClaims, *, user_agent: str | None) -> TokenPair:
        """Rotate the session of verified refresh ``claims``; 401 or 500 otherwise."""
        row = await self._repo.lock_refresh_token(claims.jti)
        if row is None or row.user_id != claims.sub:
            raise AppError(ErrorCode.AUTH_TOKEN_INVALID)
        record_user_id_hash(self._identifiers.user_id(claims.sub))  # the token is ours (S6-D8)
        expires_at = _session_expiry(row)
        if row.revoked_at is not None:
            if row.replaced_by is not None:
                await self._revoke_family(row)
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)  # S6-D2: no family revocation
        user = await self._repo.find_user_by_id(claims.sub)
        _require_active_session(user)
        return await self._rotate(row, expires_at, user_agent)

    async def _revoke_family(self, row: RefreshToken) -> None:
        """Reuse: revoke every token after this one, and keep that even as the request fails."""
        await self._repo.revoke_chain_from(row.jti, datetime.now(UTC))  # S6-D6
        _log.warning("auth_refresh_reuse_detected")  # S6-D7; the line carries user_id_hash
        await self._session.commit()

    async def _rotate(
        self, row: RefreshToken, expires_at: datetime, user_agent: str | None
    ) -> TokenPair:
        try:
            refresh = self._tokens.issue(
                row.user_id, TokenType.REFRESH, expires_at=int(expires_at.timestamp())
            )
        except ValueError:  # the family's absolute expiry has been reached (S6-D4)
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED) from None
        access = self._tokens.issue(row.user_id, TokenType.ACCESS)
        rotated_at = _utc(refresh.claims.iat)
        await self._repo.insert_refresh_token(
            user_id=row.user_id,
            jti=refresh.claims.jti,
            issued_at=rotated_at,
            expires_at=_utc(refresh.claims.exp),  # never later than the family's (D4)
            user_agent_hash=self._identifiers.user_agent(user_agent),  # S6-D5
        )
        await self._repo.mark_rotated(row.jti, refresh.claims.jti, rotated_at)  # S6-D6
        await self._session.commit()
        return TokenPair(
            access_token=access.token,
            expires_in=access.claims.exp - access.claims.iat,
            refresh_token=refresh.token,
            refresh_expires_in=refresh.claims.exp - refresh.claims.iat,
        )

    async def authenticate(self, access_token: str) -> Principal:
        """The ``Principal`` of a valid access token; 401, 500 or 503 otherwise.

        In order (ADR 0011): verify the token, which touches neither Redis nor
        PostgreSQL; refuse a denylisted one; load the user; record
        ``user_id_hash`` (S7-D5); require an active account (D5).
        """
        claims = self._tokens.verify(access_token, TokenType.ACCESS)
        if await self._denylist.is_revoked(claims):
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
        user = await self._repo.find_user_by_id(claims.sub)
        if user is None:  # S7-D6
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
        record_user_id_hash(self._identifiers.user_id(claims.sub))
        if user.status is None:
            raise _integrity_fault(ErrorCode.INTERNAL_ERROR)
        if user.status is not UserStatus.ACTIVE:  # S7-D14
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
        return Principal(claims)

    async def logout(self, principal: Principal, request: LogoutRequest) -> None:
        """End the session: S7-D7 for the refresh token, then the S7-D8 write order."""
        presented = self._verified_refresh_claims(request.refresh_token.get_secret_value())
        if presented is not None:
            if presented.sub != principal.user_id:
                raise AppError(ErrorCode.FORBIDDEN_NOT_PERMITTED)
            row = await self._repo.lock_refresh_token(presented.jti)
            if row is not None:
                if row.user_id != principal.user_id:
                    raise AppError(ErrorCode.FORBIDDEN_NOT_PERMITTED)
                await self._repo.revoke_chain_from(row.jti, datetime.now(UTC))  # S7-D9
        await self._denylist.revoke(principal.claims)  # a failure here rolls back the above
        await self._session.commit()

    def _verified_refresh_claims(self, token: str) -> TokenClaims | None:
        """The refresh token's claims, or None if it does not verify (S7-D7)."""
        try:
            return self._tokens.verify(token, TokenType.REFRESH)
        except AppError:  # invalid or expired: logout still goes ahead
            return None

    async def me(self, principal: Principal) -> UserProfile:
        """The caller's own profile, read again by id; the account must be active (S8-D2)."""
        user = await self._repo.find_user_by_id(principal.user_id)
        return _profile(_require_active_session(user))

    async def update_profile(
        self, principal: Principal, request: UpdateProfileRequest
    ) -> UserProfile:
        """Write the fields sent to the caller's own account (S8-D3, S8-D4) and
        commit once; ``AUTH_SESSION_EXPIRED`` if it is no longer active."""
        changes = request.model_dump(include=request.model_fields_set)
        user = await self._repo.update_profile(principal.user_id, changes)
        if user is None:  # gone, or no longer active, since authentication
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)
        profile = _profile(user)  # an integrity fault (D8) fails here, before the commit
        await self._session.commit()
        return profile

    async def account_email(self, principal: Principal) -> str:
        """The caller's stored email: the sign-in limit's subject, which the route
        applies to a deletion request before any password work (S8-D6, S8-D14)."""
        user = await self._repo.find_user_by_id(principal.user_id)
        return _require_active_session(user).email

    async def request_deletion(
        self, principal: Principal, request: DeleteAccountRequest
    ) -> DeletionRequested:
        """Mark the caller's own account for deletion and end every session (D6, D7).

        ``AUTH_INVALID_CREDENTIALS`` for a wrong password and
        ``AUTH_SESSION_EXPIRED`` for an account no longer active both write
        nothing (S8-D7, S8-D11).
        """
        user = _require_active_session(await self._repo.find_user_by_id(principal.user_id))
        password = request.password.get_secret_value()
        if not await self._passwords.verify(user.password_hash, password):  # no lock held
            raise AppError(ErrorCode.AUTH_INVALID_CREDENTIALS)
        now = datetime.now(UTC)  # S8-D8: one instant for every write
        purge_after = now + PURGE_DELAY
        if await self._repo.request_deletion(principal.user_id, now, purge_after) is None:
            raise AppError(ErrorCode.AUTH_SESSION_EXPIRED)  # not active since authentication
        await self._repo.revoke_refresh_tokens_of(principal.user_id, now)
        receipt = DeletionRequested(deletion_requested_at=now, purge_after=purge_after)
        await self._denylist.revoke(principal.claims)  # a failure here rolls back the above
        await self._session.commit()
        return receipt
