"""Cancelling a pending deletion, without a database — §47.1; ADR 0011 (K1, K2, D5,
D7).

``AuthService.cancel_deletion`` over in-memory fakes of its repository, password
hasher, denylist and session, with the real token service and a fixed clock: the
order of checks (credentials before any status), every refusal writing nothing,
the window judged by a clock read only once the account is locked, every live
refresh token revoked, the session boundary written from the new access token
before the commit, and the failure paths: a failed Redis write commits nothing;
a commit that fails after it leaves only a protective boundary. The database
behaviour itself — the row lock, the conditional update and the races — is in
``tests/auth/test_deletion_cancel.py`` and ``test_deletion_cancel_races.py``,
against the guarded test database. Every credential is synthetic.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.identifiers import IdentifierHasher
from app.core.tokens import TokenClaims, TokenService, TokenType
from app.db.models.enums import UserStatus
from app.schemas.auth import CancelDeletionRequest, LoginRequest
from app.services.auth_service import AuthService

NOW = datetime(2026, 10, 20, 12, 0, 0, tzinfo=UTC)
SECRET = "fixture-password"  # noqa: S105 - synthetic


@dataclass
class _User:
    id: uuid.UUID
    email: str
    password_hash: str
    status: UserStatus | None
    deletion_requested_at: datetime | None
    purge_after: datetime | None
    display_name: str | None = None


@dataclass
class _Repo:
    """The account and what was written to it; an UPDATE matches as SQL would."""

    user: _User | None
    events: list[str]
    writes: list[str] = field(default_factory=list)
    refresh_rows: list[dict[str, Any]] = field(default_factory=list)
    latest_issue: datetime | None = None
    last_login: tuple[uuid.UUID, datetime] | None = None

    async def find_user_by_email(self, email: str, *, key_share: bool = False) -> _User | None:
        self.events.append("find_by_email:key_share" if key_share else "find_by_email")
        return self.user if self.user and self.user.email == email else None

    async def latest_session_issue(self, user_id: uuid.UUID) -> datetime | None:
        self.events.append("latest_session_issue")
        assert self.user is not None and user_id == self.user.id
        return self.latest_issue

    async def find_user_by_id(self, user_id: uuid.UUID) -> _User | None:
        return self.user if self.user and self.user.id == user_id else None

    async def lock_user(self, user_id: uuid.UUID) -> _User | None:
        self.events.append("lock")
        return await self.find_user_by_id(user_id)

    async def revoke_refresh_tokens_of(self, user_id: uuid.UUID, at: datetime) -> int:
        self.events.append("revoke_refresh_tokens")
        self.writes.append("revoke_refresh_tokens")
        assert self.user is not None and user_id == self.user.id
        return 1 if at else 0

    async def cancel_deletion(self, user_id: uuid.UUID, now: datetime) -> _User | None:
        user = self.user
        if (
            user is None
            or user.id != user_id
            or user.status is not UserStatus.DELETION_REQUESTED
            or user.purge_after is None
            or not user.purge_after > now
        ):
            return None
        self.user = replace(
            user, status=UserStatus.ACTIVE, deletion_requested_at=None, purge_after=None
        )
        self.events.append("restore")
        self.writes.append("restore")
        return self.user

    async def insert_refresh_token(self, **values: Any) -> None:
        self.events.append("insert_refresh_token")
        self.refresh_rows.append(values)
        self.writes.append("insert_refresh_token")

    async def set_last_login(self, user_id: uuid.UUID, at: datetime) -> None:
        self.last_login = (user_id, at)
        self.writes.append("set_last_login")

    async def replace_password_hash(self, _user_id: uuid.UUID, _password_hash: str) -> None:
        self.writes.append("rehash")


class _Passwords:
    def __init__(self) -> None:
        self.verifications = 0

    async def verify(self, stored: str, password: str) -> bool:
        self.verifications += 1
        return stored == f"hash:{password}"

    async def verify_dummy(self, _password: str) -> None:
        self.verifications += 1

    def needs_rehash(self, _stored: str) -> bool:
        return False


@dataclass
class _Denylist:
    events: list[str]
    cutoffs: list[tuple[uuid.UUID, TokenClaims, int]] = field(default_factory=list)
    fail: bool = False

    async def revoke_before_session(
        self, user_id: uuid.UUID, first: TokenClaims, through: int
    ) -> None:
        self.events.append("boundary")
        if self.fail:
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)
        self.cutoffs.append((user_id, first, through))


@dataclass
class _Session:
    events: list[str]
    commits: int = 0
    fail: bool = False

    async def commit(self) -> None:
        self.events.append("commit")
        if self.fail:
            raise ConnectionError("the commit did not complete")
        self.commits += 1


@dataclass
class _World:
    service: AuthService
    repo: _Repo
    passwords: _Passwords
    denylist: _Denylist
    session: _Session
    tokens: TokenService


def _user(
    status: UserStatus | None = UserStatus.DELETION_REQUESTED,
    purge_after: datetime | None = NOW + timedelta(days=1),
) -> _User:
    return _User(
        id=uuid.uuid4(),
        email="reader@example.test",
        password_hash=f"hash:{SECRET}",
        status=status,
        deletion_requested_at=None if purge_after is None else purge_after - timedelta(days=30),
        purge_after=purge_after,
    )


def _world(settings: Settings, user: _User | None, *, clock: datetime = NOW) -> _World:
    events: list[str] = []
    repo, passwords = _Repo(user, events), _Passwords()
    denylist, session = _Denylist(events), _Session(events)
    tokens = TokenService(settings)

    def read_clock() -> datetime:
        events.append("clock")
        return clock

    service = AuthService(
        session,  # type: ignore[arg-type]
        passwords,  # type: ignore[arg-type]
        tokens,
        IdentifierHasher(settings),
        denylist,  # type: ignore[arg-type]
        clock=read_clock,
    )
    service._repo = repo  # type: ignore[assignment]
    return _World(service, repo, passwords, denylist, session, tokens)


def _request(email: str = "reader@example.test", secret: str = SECRET) -> CancelDeletionRequest:
    return CancelDeletionRequest(email=email, password=SecretStr(secret))


async def _refusal(world: _World, request: CancelDeletionRequest) -> ErrorCode:
    with pytest.raises(AppError) as raised:
        await world.service.cancel_deletion(request, user_agent=None)
    assert world.session.commits == 0, "a refusal commits nothing"
    assert world.denylist.cutoffs == []
    return raised.value.code


async def test_a_pending_account_is_restored_and_signed_in_afresh(settings: Settings) -> None:
    world = _world(settings, _user())

    pair = await world.service.cancel_deletion(_request(), user_agent="fixture")

    restored = world.repo.user
    assert restored is not None
    assert (restored.status, restored.deletion_requested_at, restored.purge_after) == (
        UserStatus.ACTIVE,
        None,
        None,
    )
    assert world.repo.writes == [
        "restore",
        "revoke_refresh_tokens",  # S8-D10 and S8-D16 residuals cannot come back
        "insert_refresh_token",
        "set_last_login",
    ]
    # Locked, then the deadline's clock, then the writes; the boundary before
    # the commit, so the account is never active without it.
    # Credentials first, with no lock; then locked, the deadline's clock, the
    # writes; the boundary before the commit, so the account is never active
    # without it.
    assert world.repo.events == [
        "find_by_email",  # not FOR KEY SHARE: two restorations would deadlock
        "lock",
        "clock",
        "restore",
        "revoke_refresh_tokens",
        "latest_session_issue",
        "boundary",
        "insert_refresh_token",
        "commit",
    ]
    assert world.repo.last_login is not None and world.repo.last_login[0] == restored.id
    assert [row["user_id"] for row in world.repo.refresh_rows] == [restored.id]
    assert world.session.commits == 1
    access = world.tokens.verify(pair.access_token, TokenType.ACCESS)
    refresh = world.tokens.verify(pair.refresh_token, TokenType.REFRESH)
    assert access.sub == refresh.sub == restored.id
    # The boundary keeps only the new session's own access token; with no
    # earlier session it reaches the deadline clock's instant.
    assert world.denylist.cutoffs == [(restored.id, access, int(NOW.timestamp()))]


@pytest.mark.parametrize(
    ("email", "secret"),
    [("nobody@example.test", SECRET), ("reader@example.test", "wrong-password")],
    ids=["unknown email", "wrong password"],
)
async def test_unknown_email_and_wrong_password_are_the_same_401_after_one_hash(
    settings: Settings, email: str, secret: str
) -> None:
    world = _world(settings, _user())

    code = await _refusal(world, _request(email, secret))

    assert code is ErrorCode.AUTH_INVALID_CREDENTIALS
    assert world.passwords.verifications == 1  # one Argon2 verification either way
    assert world.repo.writes == []


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (UserStatus.ACTIVE, ErrorCode.CONFLICT_INVALID_TRANSITION),
        (UserStatus.DISABLED, ErrorCode.FORBIDDEN_ACCOUNT_DISABLED),
    ],
)
async def test_an_account_not_pending_deletion_is_refused_and_unchanged(
    settings: Settings, status: UserStatus, code: ErrorCode
) -> None:
    world = _world(settings, _user(status=status, purge_after=None))

    assert await _refusal(world, _request()) is code
    assert world.repo.writes == []


async def test_a_status_is_told_only_after_a_correct_password(settings: Settings) -> None:
    for status in (UserStatus.ACTIVE, UserStatus.DISABLED, UserStatus.DELETION_REQUESTED):
        world = _world(settings, _user(status=status))
        wrong = _request(secret="wrong-password")  # noqa: S106 - synthetic
        assert await _refusal(world, wrong) is (ErrorCode.AUTH_INVALID_CREDENTIALS)


@pytest.mark.parametrize(
    ("offset", "restored"),
    [
        (timedelta(seconds=-1), True),  # one second before purge_after
        (timedelta(microseconds=-1), True),
        (timedelta(0), False),  # exactly at purge_after: too late
        (timedelta(seconds=1), False),
    ],
    ids=["1 s before", "1 µs before", "exactly at", "1 s after"],
)
async def test_the_window_closes_at_purge_after_itself(
    settings: Settings, offset: timedelta, restored: bool
) -> None:
    purge_after = NOW + timedelta(days=1)
    world = _world(settings, _user(purge_after=purge_after), clock=purge_after + offset)

    if restored:
        await world.service.cancel_deletion(_request(), user_agent=None)
        assert world.session.commits == 1
    else:
        # Past the window the account is still scheduled for deletion: that,
        # and nothing about a purge, is what the answer says.
        assert await _refusal(world, _request()) is ErrorCode.FORBIDDEN_ACCOUNT_DELETION_PENDING
        assert world.repo.writes == []


async def test_a_retry_after_a_successful_restoration_is_409_with_no_second_session(
    settings: Settings,
) -> None:
    world = _world(settings, _user())
    await world.service.cancel_deletion(_request(), user_agent=None)

    code = await _refusal(_world_after(world), _request())

    assert code is ErrorCode.CONFLICT_INVALID_TRANSITION


def _world_after(world: _World) -> _World:
    """The same account, as a second request finds it."""
    world.session.commits = 0
    world.denylist.cutoffs.clear()
    world.repo.writes.clear()
    world.repo.events.clear()
    return world


async def test_a_failed_denylist_write_commits_nothing(settings: Settings) -> None:
    world = _world(settings, _user())
    world.denylist.fail = True

    with pytest.raises(AppError) as raised:
        await world.service.cancel_deletion(_request(), user_agent=None)

    assert raised.value.code is ErrorCode.UPSTREAM_UNAVAILABLE
    assert world.session.commits == 0  # the request's transaction rolls back
    assert "commit" not in world.repo.events
    assert "insert_refresh_token" not in world.repo.writes  # refused before any session row


async def test_an_account_purged_while_the_lock_was_awaited_is_the_generic_401(
    settings: Settings,
) -> None:
    world = _world(settings, _user())

    class _Purged(_Repo):
        async def lock_user(self, _user_id: uuid.UUID) -> _User | None:
            self.user = None  # a purge held the lock, deleted the row and committed
            return None

    world.service._repo = _Purged(world.repo.user, world.repo.events)  # type: ignore[assignment]

    assert await _refusal(world, _request()) is ErrorCode.AUTH_INVALID_CREDENTIALS


async def test_an_account_restored_while_the_lock_was_awaited_is_409(
    settings: Settings,
) -> None:
    """Two restorations at once: the second finds the first's result once locked."""
    world = _world(settings, _user())

    class _RestoredMeanwhile(_Repo):
        async def lock_user(self, _user_id: uuid.UUID) -> _User | None:
            assert self.user is not None
            self.user = replace(self.user, status=UserStatus.ACTIVE, purge_after=None)
            return self.user

    world.service._repo = _RestoredMeanwhile(  # type: ignore[assignment]
        world.repo.user, world.repo.events
    )

    assert await _refusal(world, _request()) is ErrorCode.CONFLICT_INVALID_TRANSITION
    assert "clock" not in world.repo.events  # refused before the deadline mattered


async def test_a_commit_failing_after_the_boundary_returns_no_session(
    settings: Settings,
) -> None:
    """PostgreSQL and Redis share no transaction. The boundary is written first;
    if the commit then fails, no token reaches the caller, the restoration and
    the new refresh row roll back, and the boundary only ends tokens that the
    still-pending account could not use anyway."""
    world = _world(settings, _user())
    world.session.fail = True

    with pytest.raises(ConnectionError):
        await world.service.cancel_deletion(_request(), user_agent=None)

    assert world.repo.events[-2:] == ["insert_refresh_token", "commit"]
    assert len(world.denylist.cutoffs) == 1  # written, and protective


@pytest.mark.parametrize(
    "broken",
    [
        {"status": None},
        {"purge_after": None},
    ],
    ids=["null status", "pending with no purge_after"],
)
async def test_missing_account_data_fails_closed(
    settings: Settings, broken: dict[str, Any]
) -> None:
    world = _world(settings, replace(_user(), **broken))

    assert await _refusal(world, _request()) is ErrorCode.INTERNAL_ERROR
    assert world.repo.writes == []


async def test_the_boundary_reaches_the_latest_earlier_session(settings: Settings) -> None:
    """Every earlier session's access token was issued no later than its refresh
    row, so the boundary reaches the latest of those rows, even if a clock on
    another instance stamped it after the restoration's own instant."""
    world = _world(settings, _user())
    skewed = NOW + timedelta(seconds=7)
    world.repo.latest_issue = skewed

    pair = await world.service.cancel_deletion(_request(), user_agent=None)

    access = world.tokens.verify(pair.access_token, TokenType.ACCESS)
    assert world.denylist.cutoffs == [(access.sub, access, int(skewed.timestamp()))]


async def test_sign_in_holds_the_account_for_key_share_from_its_first_read(
    settings: Settings,
) -> None:
    """A restoration's FOR UPDATE then waits for every sign-in under way."""
    world = _world(settings, _user(status=UserStatus.ACTIVE, purge_after=None))

    await world.service.login(
        LoginRequest(email="reader@example.test", password=SecretStr(SECRET)), user_agent=None
    )

    assert world.repo.events[0] == "find_by_email:key_share"
    assert world.session.commits == 1
