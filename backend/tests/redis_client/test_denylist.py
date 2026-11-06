"""The access-token denylist on a real Redis — REQ-SEC-006; ADR 0011 (B12, D16,
D18); Stage 4 S4-D1 and S4-D2.

Runs against the suite's own logical database (``TEST_REDIS_URL``, database
15), emptied around each test. The application clock is injected; every token
is synthetic, built here and never signed.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import pytest
from pydantic import SecretStr
from redis import Redis as SyncRedis

from app.core.denylist import CLOCK_SKEW_SECONDS, AccessTokenDenylist
from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.core.tokens import TokenClaims, TokenType
from tests.conftest import PLACEHOLDER_DSN, REDIS_OWNERSHIP_MARKER, SilentServer, rejected_redis_url
from tests.database.conftest import settings_for

NOW_S = 1_700_000_000  # the injected clock's origin, in epoch seconds
ACCESS_TTL_S = 900
REFUSED_URL = "redis://127.0.0.1:9/15"


@dataclass
class Clock:
    now_ms: int = NOW_S * 1000

    def __call__(self) -> int:
        return self.now_ms


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def clients() -> AsyncIterator[list[RedisClient]]:
    built: list[RedisClient] = []
    yield built
    for client in built:
        await client.close()


DenylistFactory = Callable[[str | SecretStr], AccessTokenDenylist]


@pytest.fixture
def denylist_for(clients: list[RedisClient], clock: Clock) -> DenylistFactory:
    def build(url: str | SecretStr) -> AccessTokenDenylist:
        client = RedisClient(settings_for(PLACEHOLDER_DSN, url))
        clients.append(client)
        return AccessTokenDenylist(client, clock=clock)

    return build


def _claims(
    *, exp: int = NOW_S + ACCESS_TTL_S, token_type: TokenType = TokenType.ACCESS
) -> TokenClaims:
    return TokenClaims(
        sub=uuid.uuid4(), jti=uuid.uuid4(), iat=exp - ACCESS_TTL_S, exp=exp, type=token_type
    )


def _inspect(url: SecretStr) -> SyncRedis:
    return SyncRedis.from_url(url.get_secret_value(), socket_timeout=2)


def _stored_keys(url: SecretStr) -> set[str]:
    with _inspect(url) as redis:
        return {key.decode() for key in redis.keys("*")} - {REDIS_OWNERSHIP_MARKER}


def _out_of_range_database(url: SecretStr) -> SecretStr:
    """The same server and credentials, but a database index Redis refuses."""
    parts = urlsplit(url.get_secret_value())
    return SecretStr(urlunsplit(parts._replace(path="/999999")))


# ------------------------------------------------------------ revoke / check


async def test_a_revoked_token_is_found_and_an_unrelated_one_is_not(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    denylist = denylist_for(owned_redis)
    revoked, unrelated = _claims(), _claims()
    same_user = TokenClaims(
        sub=revoked.sub, jti=uuid.uuid4(), iat=revoked.iat, exp=revoked.exp, type=TokenType.ACCESS
    )

    await denylist.revoke(revoked)

    assert await denylist.is_revoked(revoked)
    assert not await denylist.is_revoked(unrelated)
    assert not await denylist.is_revoked(same_user)  # by jti, not by user


async def test_the_key_is_exactly_cx_deny_jti(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    claims = _claims()

    await denylist_for(owned_redis).revoke(claims)

    assert _stored_keys(owned_redis) == {f"cx:deny:{claims.jti}"}
    with _inspect(owned_redis) as redis:
        assert redis.get(f"cx:deny:{claims.jti}") == b"1"


@pytest.mark.parametrize(
    "elapsed_ms", [0, 400, 1_000, 899_001], ids=["issued", "0.4s", "1s", "last-second"]
)
async def test_the_expiry_is_positive_and_never_beyond_the_tokens_lifetime(
    owned_redis: SecretStr, denylist_for: DenylistFactory, clock: Clock, elapsed_ms: int
) -> None:
    claims = _claims()
    clock.now_ms += elapsed_ms
    remaining_ms = claims.exp * 1000 - clock.now_ms

    await denylist_for(owned_redis).revoke(claims)

    with _inspect(owned_redis) as redis:
        pttl = redis.pttl(f"cx:deny:{claims.jti}")
    assert 0 < pttl <= remaining_ms
    assert remaining_ms - pttl < 1_000  # set to the remaining lifetime, not rounded


@pytest.mark.parametrize("past_ms", [0, 1, 60_000], ids=["expiring-now", "1ms-ago", "1min-ago"])
async def test_an_expired_token_writes_nothing(
    owned_redis: SecretStr, denylist_for: DenylistFactory, clock: Clock, past_ms: int
) -> None:
    claims = _claims()
    clock.now_ms = claims.exp * 1000 + past_ms
    denylist = denylist_for(owned_redis)

    await denylist.revoke(claims)

    assert _stored_keys(owned_redis) == set()
    assert not await denylist.is_revoked(claims)


async def test_an_expired_token_needs_no_redis_at_all(
    denylist_for: DenylistFactory, clock: Clock
) -> None:
    claims = _claims()
    clock.now_ms = claims.exp * 1000

    await denylist_for(REFUSED_URL).revoke(claims)  # no call, so no 503


async def test_the_entry_disappears_when_the_token_expires(
    owned_redis: SecretStr, denylist_for: DenylistFactory, clock: Clock
) -> None:
    claims = _claims()
    clock.now_ms = claims.exp * 1000 - 200  # 200 ms of lifetime left
    denylist = denylist_for(owned_redis)

    await denylist.revoke(claims)
    assert await denylist.is_revoked(claims)
    await asyncio.sleep(0.5)

    assert not await denylist.is_revoked(claims)
    assert _stored_keys(owned_redis) == set()


async def test_the_default_clock_is_real_time_in_milliseconds(
    owned_redis: SecretStr, clients: list[RedisClient]
) -> None:
    client = RedisClient(settings_for(PLACEHOLDER_DSN, owned_redis))
    clients.append(client)
    claims = _claims(exp=int(time.time()) + ACCESS_TTL_S)

    await AccessTokenDenylist(client).revoke(claims)

    with _inspect(owned_redis) as redis:
        pttl = redis.pttl(f"cx:deny:{claims.jti}")
    assert (ACCESS_TTL_S - 2) * 1000 < pttl <= ACCESS_TTL_S * 1000


async def test_revoking_twice_at_once_is_harmless(
    owned_redis: SecretStr, denylist_for: DenylistFactory, clock: Clock
) -> None:
    claims = _claims()
    denylist = denylist_for(owned_redis)

    await asyncio.gather(*(denylist.revoke(claims) for _ in range(20)))
    clock.now_ms += 10_000
    await denylist.revoke(claims)  # later: the shorter remaining lifetime

    assert _stored_keys(owned_redis) == {f"cx:deny:{claims.jti}"}
    with _inspect(owned_redis) as redis:
        assert 0 < redis.pttl(f"cx:deny:{claims.jti}") <= claims.exp * 1000 - clock.now_ms
    assert await denylist.is_revoked(claims)


async def test_refresh_claims_are_refused_before_any_redis_call(
    denylist_for: DenylistFactory,
) -> None:
    denylist = denylist_for(REFUSED_URL)  # a Redis call would be a 503 instead
    refresh = _claims(token_type=TokenType.REFRESH)

    with pytest.raises(ValueError, match="access-token claims only"):
        await denylist.revoke(refresh)
    with pytest.raises(ValueError, match="access-token claims only"):
        await denylist.is_revoked(refresh)


def test_the_denylist_exposes_only_its_three_operations() -> None:
    public = {name for name in vars(AccessTokenDenylist) if not name.startswith("_")}

    assert public == {"revoke", "revoke_before_session", "is_revoked"}


def _access(user: uuid.UUID, iat: int) -> TokenClaims:
    return TokenClaims(
        sub=user, jti=uuid.uuid4(), iat=iat, exp=iat + ACCESS_TTL_S, type=TokenType.ACCESS
    )


async def test_a_session_boundary_ends_same_second_old_tokens_but_not_its_own(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    """§47.1: whole-second iat means an old token can share the new session's
    second; only the new session's own token survives it."""
    denylist = denylist_for(owned_redis)
    user = uuid.uuid4()
    first = _access(user, NOW_S)
    same_second_old, earlier, later = (
        _access(user, NOW_S),
        _access(user, NOW_S - 1),
        _access(user, NOW_S + 1),
    )

    await denylist.revoke_before_session(user, first, first.iat)

    assert not await denylist.is_revoked(first)
    assert await denylist.is_revoked(same_second_old)
    assert await denylist.is_revoked(earlier)
    assert not await denylist.is_revoked(later)
    assert not await denylist.is_revoked(_access(uuid.uuid4(), NOW_S - 1))
    assert _stored_keys(owned_redis) == {f"cx:deny-before:{user}"}
    with _inspect(owned_redis) as redis:
        key = f"cx:deny-before:{user}"
        assert redis.get(key) == f"{NOW_S}:{first.jti}".encode()
        # Past the latest covered expiry by a second and the skew allowance.
        keep = (ACCESS_TTL_S + 1 + CLOCK_SKEW_SECONDS) * 1000
        assert keep - 5_000 < int(redis.pttl(key)) <= keep


async def test_a_boundary_through_a_later_stamp_covers_a_skewed_old_token(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    """An old session stamped later than the new one, by another instance's clock,
    is covered up to its refresh row's issue time; the new token still works."""
    denylist = denylist_for(owned_redis)
    user = uuid.uuid4()
    first, skewed_old = _access(user, NOW_S), _access(user, NOW_S + 3)

    await denylist.revoke_before_session(user, first, NOW_S + 3)

    assert await denylist.is_revoked(skewed_old)
    assert not await denylist.is_revoked(first)
    assert not await denylist.is_revoked(_access(user, NOW_S + 4))
    with _inspect(owned_redis) as redis:
        key = f"cx:deny-before:{user}"
        assert redis.get(key) == f"{NOW_S + 3}:{first.jti}".encode()
        keep = (3 + ACCESS_TTL_S + 1 + CLOCK_SKEW_SECONDS) * 1000
        assert keep - 5_000 < int(redis.pttl(key)) <= keep


async def test_the_boundary_script_never_shortens_a_boundary_s_expiry(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    """A refused earlier write leaves the expiry alone, and an equal-second write
    keeps the longer of its keep and what is left."""
    denylist = denylist_for(owned_redis)
    user = uuid.uuid4()
    key = f"cx:deny-before:{user}"
    first = _access(user, NOW_S)
    await denylist.revoke_before_session(user, first, NOW_S + 30)
    with _inspect(owned_redis) as redis:
        long_left = int(redis.pttl(key))

    earlier = _access(user, NOW_S - 50)  # refused: an earlier second
    await denylist.revoke_before_session(user, earlier, NOW_S - 50)
    same = _access(user, NOW_S + 30)  # equal second, a much shorter keep of its own
    await denylist.revoke_before_session(user, same, NOW_S + 30)

    with _inspect(owned_redis) as redis:
        assert redis.get(key) == f"{NOW_S + 30}:{same.jti}".encode()
        assert int(redis.pttl(key)) > long_left - 5_000  # not shortened
    assert await denylist.is_revoked(first)  # only the latest restoration's is kept
    assert not await denylist.is_revoked(same)


async def test_the_boundary_script_never_moves_a_boundary_backwards(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    denylist = denylist_for(owned_redis)
    user = uuid.uuid4()
    later, earlier = _access(user, NOW_S + 10), _access(user, NOW_S)

    await denylist.revoke_before_session(user, later, later.iat)
    await denylist.revoke_before_session(user, earlier, earlier.iat)  # a delayed, older write

    with _inspect(owned_redis) as redis:
        assert redis.get(f"cx:deny-before:{user}") == f"{NOW_S + 10}:{later.jti}".encode()
    assert await denylist.is_revoked(earlier)
    assert not await denylist.is_revoked(later)


# ----------------------------------------------------- failing closed (B12)


async def _assert_both_unavailable(denylist: AccessTokenDenylist) -> None:
    for operation in (denylist.revoke, denylist.is_revoked):
        with pytest.raises(AppError) as caught:
            await operation(_claims())
        assert caught.value.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_a_refused_connection_fails_closed(denylist_for: DenylistFactory) -> None:
    await _assert_both_unavailable(denylist_for(REFUSED_URL))


async def test_rejected_credentials_fail_closed(
    test_redis_url: SecretStr, denylist_for: DenylistFactory
) -> None:
    await _assert_both_unavailable(denylist_for(rejected_redis_url(test_redis_url)[0]))


async def test_an_error_reply_fails_closed(
    test_redis_url: SecretStr, denylist_for: DenylistFactory
) -> None:
    """Redis answers SELECT 999999 with an error reply (16 databases configured)."""
    await _assert_both_unavailable(denylist_for(_out_of_range_database(test_redis_url)))


async def test_a_silent_server_fails_closed_without_retrying(
    silent_server: SilentServer, denylist_for: DenylistFactory
) -> None:
    denylist = denylist_for(f"redis://127.0.0.1:{silent_server.port}/15")

    with pytest.raises(AppError) as caught:
        await denylist.is_revoked(_claims())

    assert caught.value.code is ErrorCode.UPSTREAM_UNAVAILABLE
    assert len(silent_server.accepted) == 1  # one attempt: retries are off


async def test_there_is_no_local_fallback(
    owned_redis: SecretStr, denylist_for: DenylistFactory
) -> None:
    """A failed revoke is remembered nowhere, and a failed check is never "not revoked"."""
    healthy, broken = denylist_for(owned_redis), denylist_for(REFUSED_URL)
    claims = _claims()

    with pytest.raises(AppError):
        await broken.revoke(claims)
    assert not await healthy.is_revoked(claims)
    assert _stored_keys(owned_redis) == set()

    await healthy.revoke(claims)
    with pytest.raises(AppError):
        await broken.is_revoked(claims)
    assert set(vars(broken)) == {"_redis", "_clock"}  # no cache or counter to fall back on
