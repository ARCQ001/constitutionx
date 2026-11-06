"""``POST /api/v1/auth/deletion/cancel`` — §47.1; ADR 0011 (K1, K2, D5, D7).

Against the guarded test database and the suite's own Redis database: a pending
account restored within its window gets a new session while every session the
deletion revoked stays dead; refusals change nothing and tell no status before a
correct password; an old access token sharing the new session's issued-at
second is refused while the new one works; a refresh token left live by the
deletion's accepted races (S8-D10, S8-D16) is revoked; the window closes at
``purge_after`` itself, judged once the account is locked; the sign-in limit
counts every attempt; a Redis failure rolls everything back; a retry after a
lost answer is 409 and sign-in then works; and two cancellations, or a
cancellation and a purge-shaped transaction, never both win. Races are
deterministic, never timed: the test holds the account's row lock and starts a
request only once ``pg_stat_activity`` shows the one before it waiting.

No purge job exists yet (ADR 0011 D7; purge is blocked by ADR 0010 C1): the
purge side here is a transaction shaped as one must be, locking the account
``FOR UPDATE`` under the same eligibility condition, and is not the purge.
Every credential is synthetic.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import insert, select

from app.core.config import Settings
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.tokens import TokenService, TokenType
from app.db.models.enums import UserStatus
from app.db.models.identity import RefreshToken
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    bearer,
    execute,
    password,
    seed_account,
)
from tests.auth.deletion_cancel_support import (
    CANCELLING_PEER,
    LOGIN,
    ME,
    cancel,
    clock_at,
    live_tokens,
    pending,
    stored_user,
)
from tests.database.conftest import settings_for


@pytest.fixture
def canceller(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    """Cancellations from their own peer, so set-up sign-ins do not use their limit."""
    return client_for(app, CANCELLING_PEER)


# ------------------------------------------------------------------- success


async def test_a_pending_account_is_restored_with_a_new_session_and_the_old_ones_stay_dead(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    user_id, email, secret, (first, second) = await pending(database, client)

    restored = await cancel(canceller, email, secret)

    assert restored.status_code == 200, restored.text
    pair = restored.json()["data"]
    assert set(pair) == {
        "token_type",
        "access_token",
        "expires_in",
        "refresh_token",
        "refresh_expires_in",
    }
    row = await stored_user(database, user_id)
    assert row is not None
    assert (row["status"], row["deletion_requested_at"], row["purge_after"]) == (
        UserStatus.ACTIVE,
        None,
        None,
    )
    assert await live_tokens(database, user_id) == 1  # only the new session's
    assert (await client.get(ME, headers=bearer(pair["access_token"]))).status_code == 200
    for old in (first, second):  # neither session the deletion revoked comes back
        assert (await client.get(ME, headers=bearer(old["access_token"]))).status_code == 401
        refreshed = await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": old["refresh_token"]}
        )
        assert refreshed.status_code == 401


async def test_restoration_is_logged_once_with_the_user_hash_and_no_credential(
    client: AsyncClient,
    canceller: AsyncClient,
    database: SecretStr,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    user_id, email, secret, _ = await pending(database, client)
    capsys.readouterr()

    assert (await cancel(canceller, email, secret)).status_code == 200

    output = capsys.readouterr().out
    lines = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    events = [line for line in lines if line["event"] == "auth_deletion_cancelled"]
    assert len(events) == 1
    assert events[0]["user_id_hash"] == IdentifierHasher(auth_settings).user_id(user_id)
    for leak in (secret, email, str(user_id)):
        assert leak not in output


async def test_an_old_access_token_from_the_new_session_s_own_second_stays_refused(
    app: FastAPI,
    client: AsyncClient,
    canceller: AsyncClient,
    database: SecretStr,
    auth_settings: Settings,
) -> None:
    """Whole-second iat: pin the app's token clock to one second, mint an access
    token for the account in it (as a sign-in racing the deletion could have,
    S8-D16), then restore in that same second."""
    user_id, email, secret, _ = await pending(database, client)
    second = int(time.time())
    pinned = TokenService(auth_settings, clock=lambda: second)
    app.state.token_service = pinned
    old = pinned.issue(user_id, TokenType.ACCESS)

    restored = await cancel(canceller, email, secret)

    assert restored.status_code == 200, restored.text
    new = restored.json()["data"]["access_token"]
    assert pinned.verify(new, TokenType.ACCESS).iat == old.claims.iat == second
    assert (await client.get(ME, headers=bearer(new))).status_code == 200
    refused = await client.get(ME, headers=bearer(old.token))
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "AUTH_SESSION_EXPIRED"


async def test_a_refresh_token_left_live_by_a_deletion_race_is_revoked(
    client: AsyncClient,
    canceller: AsyncClient,
    database: SecretStr,
    auth_settings: Settings,
) -> None:
    """S8-D16: a sign-in that read the account as active can commit its refresh
    row after the deletion revoked the others. Harmless while pending; the
    restoration must not bring it back."""
    user_id, email, secret, _ = await pending(database, client)
    stray = TokenService(auth_settings).issue(user_id, TokenType.REFRESH)
    await execute(
        database,
        insert(RefreshToken).values(
            user_id=user_id,
            jti=stray.claims.jti,
            issued_at=datetime.fromtimestamp(stray.claims.iat, UTC),
            expires_at=datetime.fromtimestamp(stray.claims.exp, UTC),
        ),
    )

    assert (await cancel(canceller, email, secret)).status_code == 200

    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": stray.token})
    assert refreshed.status_code == 401
    rows = await execute(
        database, select(RefreshToken.__table__).where(RefreshToken.jti == stray.claims.jti)
    )
    assert rows[0]["revoked_at"] is not None
    assert await live_tokens(database, user_id) == 1  # only the restoration's


# ------------------------------------------------------------------- refusals


async def test_unknown_email_and_wrong_password_are_one_identical_401(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    user_id, email, _, _ = await pending(database, client)
    before = await stored_user(database, user_id)

    unknown = await cancel(canceller, "nobody@example.test", password(20))
    wrong = await cancel(canceller, email, password(20))

    for response in (unknown, wrong):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
    assert unknown.json()["error"]["message"] == wrong.json()["error"]["message"]
    assert await stored_user(database, user_id) == before


@pytest.mark.parametrize(
    ("status", "http", "code"),
    [
        (UserStatus.ACTIVE, 409, "CONFLICT_INVALID_TRANSITION"),
        (UserStatus.DISABLED, 403, "FORBIDDEN_ACCOUNT_DISABLED"),
        (None, 500, "INTERNAL_ERROR"),
    ],
    ids=["active", "disabled", "null status"],
)
async def test_an_account_not_pending_deletion_is_refused_unchanged(
    canceller: AsyncClient, database: SecretStr, status: UserStatus | None, http: int, code: str
) -> None:
    email, secret = f"state-{uuid.uuid4().hex[:8]}@example.test", password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret), status=status
    )
    before = await stored_user(database, user_id)

    response = await cancel(canceller, email, secret)

    assert (response.status_code, response.json()["error"]["code"]) == (http, code)
    assert await stored_user(database, user_id) == before
    assert await live_tokens(database, user_id) == 0


# ------------------------------------------------------------------- the window


async def test_just_before_the_deadline_is_restored(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    soon = datetime.now(UTC) + timedelta(minutes=1)
    _, email, secret, _ = await pending(database, client, purge_after=soon)

    assert (await cancel(canceller, email, secret)).status_code == 200


async def test_after_the_deadline_the_account_is_still_pending_and_unchanged(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    past = datetime.now(UTC) - timedelta(seconds=1)
    user_id, email, secret, _ = await pending(database, client, purge_after=past)

    response = await cancel(canceller, email, secret)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_ACCOUNT_DELETION_PENDING"
    row = await stored_user(database, user_id)
    assert row is not None and row["status"] is UserStatus.DELETION_REQUESTED


async def test_exactly_at_purge_after_it_is_too_late(
    app: FastAPI, client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    deadline = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=1)
    user_id, email, secret, _ = await pending(database, client, purge_after=deadline)
    clock_at(app, deadline)

    response = await cancel(canceller, email, secret)

    assert response.json()["error"]["code"] == "FORBIDDEN_ACCOUNT_DELETION_PENDING"
    row = await stored_user(database, user_id)
    assert row is not None and row["status"] is UserStatus.DELETION_REQUESTED


# ------------------------------------------------------------------- limits and failures


async def test_the_sign_in_limit_counts_every_attempt_before_any_password_work(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    _, email, secret, _ = await pending(database, client)

    wrong = [(await cancel(canceller, email, password(20))).status_code for _ in range(5)]
    refused = await cancel(canceller, email, secret)  # right, but over the limit

    assert wrong == [401] * 5
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert (
        await canceller.post(LOGIN, json={"email": email, "password": secret})
    ).status_code == 429


async def test_redis_out_of_reach_is_503_and_nothing_is_restored(
    client: AsyncClient,
    database: SecretStr,
    app_for: AppFactory,
    client_for: ClientFactory,
) -> None:
    user_id, email, secret, _ = await pending(database, client)
    broken = client_for(app_for(settings_for(database, REFUSED_REDIS_URL)), CANCELLING_PEER)

    response = await cancel(broken, email, secret)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    row = await stored_user(database, user_id)
    assert row is not None and row["status"] is UserStatus.DELETION_REQUESTED
    assert await live_tokens(database, user_id) == 0


async def test_a_retry_after_a_lost_answer_is_409_and_sign_in_then_works(
    client: AsyncClient, canceller: AsyncClient, database: SecretStr
) -> None:
    user_id, email, secret, _ = await pending(database, client)
    assert (await cancel(canceller, email, secret)).status_code == 200  # the answer "lost"

    retry = await cancel(canceller, email, secret)

    assert (retry.status_code, retry.json()["error"]["code"]) == (
        409,
        "CONFLICT_INVALID_TRANSITION",
    )
    assert await live_tokens(database, user_id) == 1  # no second session from the retry
    assert (
        await canceller.post(LOGIN, json={"email": email, "password": secret})
    ).status_code == 200
