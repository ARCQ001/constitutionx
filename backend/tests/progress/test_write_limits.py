"""The write limits through the routes — spec v3.4 §9.6, ADR 0014.

Order: authentication (401), validation (400, never counted), then the limit, then the
idempotency lookup — so a replayed key counts like any other request. Over the limit is
429 ``RATE_LIMITED`` with ``Retry-After`` and the ``X-RateLimit-*`` headers, and nothing
is written. The groups' windows are shrunk here so the HTTP path can be driven to both
of them quickly; their real sizes are pinned in ``tests/redis_client/test_write_limits.py``
and ``tests/unit/test_rate_limit_rules.py``.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core import rate_limit
from app.core.config import Settings
from app.core.rate_limit import RateLimiter, RateLimitGroup, Window
from tests.auth.conftest import SignedIn, sign_in
from tests.learn.conftest import Learn
from tests.progress.conftest import (
    Quizzes,
    all_right,
    detail,
    event,
    items,
    key,
    post_event,
    submit,
)

T0 = 1_700_000_000_000


class _Clock:
    def __init__(self) -> None:
        self.now_ms = T0

    def __call__(self) -> int:
        return self.now_ms


@pytest.fixture
def clock(app: FastAPI, auth_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> _Clock:
    """Small windows (3 a minute, 5 an hour) and the limiter's clock under the test's
    control."""
    small = (Window(3, 60), Window(5, 3_600))
    for name in ("PROGRESS_WRITE", "QUIZ_ATTEMPT"):
        group: RateLimitGroup = getattr(rate_limit, name)
        monkeypatch.setattr(rate_limit, name, RateLimitGroup(group.name, group.purpose, small))
    ticking = _Clock()
    app.state.rate_limiter = RateLimiter(auth_settings, app.state.redis, clock=ticking)
    return ticking


async def test_progress_writes_hit_the_minute_then_the_hour_window(
    client: AsyncClient, learn: Learn, reader: SignedIn, clock: _Clock
) -> None:
    module, headers = await learn.module(1), key()
    body = event(module)
    first = await post_event(client, reader, body, headers)
    replays = [await post_event(client, reader, body, headers) for _ in range(2)]  # count too

    refused = await post_event(client, reader, event(module))

    assert [r.status_code for r in (first, *replays)] == [200, 200, 200]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert int(refused.headers["Retry-After"]) >= 1
    assert refused.headers["X-RateLimit-Limit"] == "3"
    assert refused.headers["X-RateLimit-Remaining"] == "0"
    assert len(await items(learn.database, reader.user_id)) == 1

    clock.now_ms = T0 + 61_000  # a fresh minute: two left in the hour
    assert (await post_event(client, reader, event(module))).status_code == 200
    assert (await post_event(client, reader, event(module))).status_code == 200
    over_hour = await post_event(client, reader, event(module))
    assert over_hour.status_code == 429
    assert over_hour.headers["X-RateLimit-Limit"] == "5"


async def test_a_validation_failure_is_not_counted(
    client: AsyncClient, learn: Learn, reader: SignedIn, clock: _Clock
) -> None:
    module = await learn.module(1)
    for _ in range(5):
        bad = await post_event(client, reader, {**event(module), "user_id": "x"})
        assert bad.status_code == 400

    assert (await post_event(client, reader, event(module))).status_code == 200


async def test_each_user_has_their_own_write_limits(
    client: AsyncClient,
    learn: Learn,
    reader: SignedIn,
    database: SecretStr,
    quizzes: Quizzes,
    clock: _Clock,
) -> None:
    other = await sign_in(client, database, "other@example.org")
    module = await learn.module(1)
    for _ in range(3):
        await post_event(client, reader, event(module))

    assert (await post_event(client, reader, event(module))).status_code == 429
    assert (await post_event(client, other, event(module))).status_code == 200

    quiz_id = await quizzes.quiz()
    await quizzes.question(quiz_id)
    body = all_right(await detail(client, reader, quiz_id))
    attempts = [await submit(client, reader, quiz_id, body) for _ in range(4)]  # its own group
    assert [r.status_code for r in attempts] == [201, 201, 201, 429]
    assert (await submit(client, other, quiz_id, body)).status_code == 201
