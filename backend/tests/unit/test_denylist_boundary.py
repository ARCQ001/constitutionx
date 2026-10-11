"""The per-account session boundary — REQ-SEC-006; §47.1; ADR 0011 (B12).

Deterministic and without a server: an in-memory stand-in for Redis that applies
the boundary script's rule (the real Lua runs in
``tests/redis_client/test_denylist.py``), and explicit token claims with chosen
``iat`` and ``jti``. Access tokens carry whole-second ``iat`` and no session id,
so an old token can share the new session's second: only the new session's own
token survives that second.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.core.denylist import CLOCK_SKEW_SECONDS, AccessTokenDenylist
from app.core.tokens import TokenClaims, TokenType

LIFETIME = 900
SECOND = 1_000_000


class _FakeRedis:
    """``SET``/``MGET`` and the boundary script, as Redis would answer them."""

    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.expiry_ms: dict[str, int] = {}

    async def set(self, key: str, value: Any, *, px: int | None = None) -> None:
        self.values[key] = str(value).encode()
        self.expiry_ms[key] = px or 0

    async def mget(self, keys: list[str]) -> list[bytes | None]:
        return [self.values.get(key) for key in keys]

    async def eval(self, _script: str, numkeys: int, *args: Any) -> int:
        """The script's rule: refuse an earlier second; never shorten (``PTTL``)."""
        assert numkeys == 1
        key, second, jti, keep_ms = args
        keep = int(keep_ms)
        current = self.values.get(key)
        if current is not None:
            if int(current.decode().split(":")[0]) > int(second):
                return 0
            keep = max(keep, self.expiry_ms[key])
        self.values[key] = f"{second}:{jti}".encode()
        self.expiry_ms[key] = keep
        return 1


class _FakeClient:
    def __init__(self) -> None:
        self.redis = _FakeRedis()

    async def run[T](self, operation: Callable[[Any], Awaitable[T]]) -> T:
        return await operation(self.redis)


def _token(user: uuid.UUID, iat: int, jti: uuid.UUID | None = None) -> TokenClaims:
    return TokenClaims(
        sub=user, jti=jti or uuid.uuid4(), iat=iat, exp=iat + LIFETIME, type=TokenType.ACCESS
    )


def _denylist() -> tuple[AccessTokenDenylist, _FakeClient]:
    client = _FakeClient()
    return AccessTokenDenylist(client, clock=lambda: SECOND * 1000), client  # type: ignore[arg-type]


async def test_an_old_token_sharing_the_new_session_s_second_is_revoked() -> None:
    denylist, _ = _denylist()
    user = uuid.uuid4()
    first = _token(user, SECOND)
    same_second_old = _token(user, SECOND)  # issued in the same second, earlier

    await denylist.revoke_before_session(user, first, first.iat)

    assert await denylist.is_revoked(same_second_old) is True
    assert await denylist.is_revoked(first) is False  # the new session works at once


@pytest.mark.parametrize(
    ("offset", "revoked"),
    [(-900, True), (-1, True), (0, True), (1, False), (2, False)],
    ids=["oldest live", "1 s before", "same second", "1 s after", "2 s after"],
)
async def test_other_tokens_around_the_boundary(offset: int, revoked: bool) -> None:
    denylist, _ = _denylist()
    user = uuid.uuid4()
    first = _token(user, SECOND)
    await denylist.revoke_before_session(user, first, first.iat)

    assert await denylist.is_revoked(_token(user, SECOND + offset)) is revoked


async def test_an_old_token_stamped_later_than_the_new_one_is_covered_by_through() -> None:
    """Clocks differ between instances: a session committed before the restoration
    can carry a later iat. ``through`` — its refresh row's issue time — covers it,
    and the new session's own token still works."""
    denylist, client = _denylist()
    user = uuid.uuid4()
    first = _token(user, SECOND)
    skewed_old = _token(user, SECOND + 3)

    await denylist.revoke_before_session(user, first, SECOND + 3)

    assert await denylist.is_revoked(skewed_old) is True
    assert await denylist.is_revoked(first) is False
    assert await denylist.is_revoked(_token(user, SECOND + 4)) is False
    stored = client.redis.values[f"cx:deny-before:{user}"]
    assert stored == f"{SECOND + 3}:{first.jti}".encode()
    # Kept until a token stamped SECOND + 3 has expired: the reach is part of it.
    assert client.redis.expiry_ms[f"cx:deny-before:{user}"] == (
        (3 + LIFETIME + 1 + CLOCK_SKEW_SECONDS) * 1000
    )


async def test_another_account_is_untouched() -> None:
    denylist, _ = _denylist()
    user, other = uuid.uuid4(), uuid.uuid4()
    first = _token(user, SECOND)
    await denylist.revoke_before_session(user, first, first.iat)

    assert await denylist.is_revoked(_token(other, SECOND - 1)) is False
    assert await denylist.is_revoked(_token(other, SECOND)) is False


async def test_the_boundary_outlives_every_token_it_covers() -> None:
    denylist, client = _denylist()
    user = uuid.uuid4()
    first = _token(user, SECOND)

    await denylist.revoke_before_session(user, first, first.iat)

    # Covered tokens are valid only before SECOND + LIFETIME (no leeway); one
    # second covers a write made late in first's second, and the skew allowance
    # instance and Redis clocks behind first's.
    assert client.redis.expiry_ms[f"cx:deny-before:{user}"] == (
        (LIFETIME + 1 + CLOCK_SKEW_SECONDS) * 1000
    )


async def test_an_earlier_boundary_never_replaces_a_later_one() -> None:
    denylist, client = _denylist()
    user = uuid.uuid4()
    later, earlier = _token(user, SECOND + 10), _token(user, SECOND)

    await denylist.revoke_before_session(user, later, later.iat)
    await denylist.revoke_before_session(user, earlier, earlier.iat)  # a delayed, older write

    assert client.redis.values[f"cx:deny-before:{user}"] == f"{SECOND + 10}:{later.jti}".encode()
    assert await denylist.is_revoked(earlier) is True
    assert await denylist.is_revoked(later) is False


async def test_a_refused_earlier_write_leaves_the_expiry_untouched() -> None:
    denylist, client = _denylist()
    user = uuid.uuid4()
    later = _token(user, SECOND + 10)
    await denylist.revoke_before_session(user, later, later.iat)
    client.redis.expiry_ms[f"cx:deny-before:{user}"] = 5_000  # time has passed

    earlier = _token(user, SECOND)  # a delayed write, with a long keep of its own
    await denylist.revoke_before_session(user, earlier, SECOND + 5)

    assert client.redis.expiry_ms[f"cx:deny-before:{user}"] == 5_000
    assert client.redis.values[f"cx:deny-before:{user}"] == f"{SECOND + 10}:{later.jti}".encode()


async def test_an_equal_second_write_never_shortens_the_expiry() -> None:
    """A second token at the same boundary second (its own iat later, through a
    skewed reach) computes a shorter keep; the key keeps the longer."""
    denylist, client = _denylist()
    user = uuid.uuid4()
    one = _token(user, SECOND)
    await denylist.revoke_before_session(user, one, SECOND + 4)
    before = client.redis.expiry_ms[f"cx:deny-before:{user}"]

    two = _token(user, SECOND + 4)
    await denylist.revoke_before_session(user, two, SECOND + 4)

    assert client.redis.expiry_ms[f"cx:deny-before:{user}"] == before
    assert client.redis.values[f"cx:deny-before:{user}"] == f"{SECOND + 4}:{two.jti}".encode()


async def test_a_new_boundary_in_the_same_second_keeps_only_its_own_token() -> None:
    """Restored, deleted and restored again within one second: the later session's
    token is the one kept; the earlier one's was already denied by the deletion."""
    denylist, _ = _denylist()
    user = uuid.uuid4()
    one, two = _token(user, SECOND), _token(user, SECOND)

    await denylist.revoke_before_session(user, one, one.iat)
    await denylist.revoke_before_session(user, two, two.iat)

    assert await denylist.is_revoked(two) is False
    assert await denylist.is_revoked(one) is True


async def test_the_single_token_denylist_still_works_beside_a_boundary() -> None:
    denylist, _ = _denylist()
    user = uuid.uuid4()
    first = _token(user, SECOND)
    await denylist.revoke_before_session(user, first, first.iat)

    await denylist.revoke(first)  # logout of the new session

    assert await denylist.is_revoked(first) is True


async def test_no_boundary_and_no_entry_is_not_revoked() -> None:
    denylist, _ = _denylist()

    assert await denylist.is_revoked(_token(uuid.uuid4(), 1)) is False


@pytest.mark.parametrize("wrong", ["refresh", "other user"])
async def test_a_boundary_takes_only_the_account_s_new_access_token(wrong: str) -> None:
    denylist, _ = _denylist()
    user = uuid.uuid4()
    token = _token(user, SECOND)
    if wrong == "refresh":
        token = TokenClaims(
            sub=user, jti=token.jti, iat=token.iat, exp=token.exp, type=TokenType.REFRESH
        )
        target = user
    else:
        target = uuid.uuid4()

    with pytest.raises(ValueError, match="new session's access token"):
        await denylist.revoke_before_session(target, token, token.iat)
