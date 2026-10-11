"""Shared steps for the deletion-cancellation tests — §47.1; ADR 0011 (D5, D7).

Not a test module: the requests, the account set-up, the readings of what is
stored, the deletion-window clock override and the lock-wait observer that
``test_deletion_cancel.py`` and ``test_deletion_cancel_races.py`` both use.
Every credential is synthetic.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.v1.auth.dependencies import get_auth_service
from app.core.denylist import AccessTokenDenylist
from app.core.deps import (
    get_db_session,
    get_denylist,
    get_identifier_hasher,
    get_password_hasher,
    get_token_service,
)
from app.core.identifiers import IdentifierHasher
from app.core.passwords import PasswordHasher
from app.core.tokens import TokenService
from app.db.models.identity import RefreshToken, User
from app.services.auth_service import AuthService
from tests.auth.conftest import bearer, execute, password, seed_account

CANCEL = "/api/v1/auth/deletion/cancel"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
CANCELLING_PEER = "198.51.100.47"


async def login(client: AsyncClient, email: str, secret: str) -> dict[str, Any]:
    response = await client.post(LOGIN, json={"email": email, "password": secret})
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()["data"]
    return data


async def cancel(client: AsyncClient, email: str, secret: str) -> Response:
    return await client.post(CANCEL, json={"email": email, "password": secret})


async def stored_user(database: SecretStr, user_id: uuid.UUID) -> dict[str, Any] | None:
    rows = await execute(database, select(User.__table__).where(User.id == user_id))
    return rows[0] if rows else None


async def live_tokens(database: SecretStr, user_id: uuid.UUID) -> int:
    rows = await execute(
        database,
        select(RefreshToken.__table__).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        ),
    )
    return len(rows)


async def pending(
    database: SecretStr, client: AsyncClient, *, purge_after: datetime | None = None
) -> tuple[uuid.UUID, str, str, list[dict[str, Any]]]:
    """An account signed in twice, then deleted through the real endpoint from the
    first session. Returns its id, email, password and both sessions."""
    email, secret = f"pending-{uuid.uuid4().hex[:8]}@example.test", password(20)
    user_id = await seed_account(
        database, email=email, password_hash=await PasswordHasher().hash(secret)
    )
    sessions = [await login(client, email, secret) for _ in range(2)]
    deleted = await client.request(
        "DELETE", ME, json={"password": secret}, headers=bearer(sessions[0]["access_token"])
    )
    assert deleted.status_code == 202, deleted.text
    if purge_after is not None:
        await execute(
            database, update(User).where(User.id == user_id).values(purge_after=purge_after)
        )
    return user_id, email, secret, sessions


def clock_at(app: FastAPI, now: datetime | Callable[[], datetime]) -> None:
    """The app's auth service, built from the same parts, with its deletion-window
    clock fixed at ``now`` (or read from it, if callable)."""
    clock = now if callable(now) else (lambda: now)

    def fixed(
        session: Annotated[AsyncSession, Depends(get_db_session)],
        passwords: Annotated[PasswordHasher, Depends(get_password_hasher)],
        tokens: Annotated[TokenService, Depends(get_token_service)],
        identifiers: Annotated[IdentifierHasher, Depends(get_identifier_hasher)],
        denylist: Annotated[AccessTokenDenylist, Depends(get_denylist)],
    ) -> AuthService:
        return AuthService(session, passwords, tokens, identifiers, denylist, clock=clock)

    app.dependency_overrides[get_auth_service] = fixed


async def until_waiting(engine: AsyncEngine, count: int) -> None:
    deadline = time.monotonic() + 10
    query = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with engine.connect() as observer:
        while int(await observer.scalar(query) or 0) < count:
            assert time.monotonic() < deadline, "the request never waited on the lock"
            await asyncio.sleep(0.01)
