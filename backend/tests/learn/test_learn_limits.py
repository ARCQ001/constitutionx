"""The "Content reads" limit on the Learn routes — §9.6 (REQ-API-010); ADR 0013 ("API
contract"); ADR 0012; ADR 0011 (B12, C6).

300 requests per minute per authenticated user, in the one content-read allowance the
Articles routes use too, counted in Redis after authentication and validation, before
the content query. A refusal is 429 with ``Retry-After``; Redis out of reach is 503.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr

from tests.articles.conftest import ARTICLES, auth
from tests.auth.conftest import (
    REFUSED_REDIS_URL,
    AppFactory,
    ClientFactory,
    SignedIn,
    sign_in,
)
from tests.database.conftest import settings_for
from tests.learn.conftest import MODULES, Learn

LIMIT = 300


def _limit(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


async def test_300_reads_a_minute_across_list_and_detail_then_429(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module_id = await learn.module(1)
    paths = [MODULES, f"{MODULES}/{module_id}"]
    remaining = []
    for n in range(LIMIT):
        response = await client.get(paths[n % 2], headers=auth(reader))
        assert response.status_code == 200
        remaining.append(_limit(response))

    refused = await client.get(f"{MODULES}/{module_id}", headers=auth(reader))

    assert remaining == [("300", str(n)) for n in range(LIMIT - 1, -1, -1)]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert _limit(refused) == ("300", "0")
    assert refused.headers["Cache-Control"] == "no-store"
    assert "Fixture" not in refused.text


async def test_learn_and_articles_share_one_content_read_allowance(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await learn.module(1)
    for _ in range(LIMIT - 1):
        assert (await client.get(ARTICLES, headers=auth(reader))).status_code == 200

    last = await client.get(MODULES, headers=auth(reader))
    refused = await client.get(MODULES, headers=auth(reader))

    assert last.status_code == 200 and _limit(last) == ("300", "0")
    assert refused.status_code == 429


async def test_the_limit_is_per_user(
    app: FastAPI, client_for: ClientFactory, database: SecretStr, learn: Learn, reader: SignedIn
) -> None:
    client = client_for(app)
    for _ in range(LIMIT):
        assert (await client.get(MODULES, headers=auth(reader))).status_code == 200
    other = await sign_in(client, database, "other.reader@example.org")

    assert (await client.get(MODULES, headers=auth(reader))).status_code == 429
    response = await client.get(MODULES, headers=auth(other))

    assert response.status_code == 200
    assert _limit(response) == ("300", "299")


async def test_unreachable_redis_is_503_with_nothing_internal(
    app_for: AppFactory,
    client_for: ClientFactory,
    database: SecretStr,
    learn: Learn,
    reader: SignedIn,
) -> None:
    broken = client_for(app_for(settings_for(database, REFUSED_REDIS_URL)))

    response = await broken.get(MODULES, headers=auth(reader))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    for detail in ("redis", "Redis", "127.0.0.1", ":9"):
        assert detail not in response.text


@pytest.mark.parametrize("path_suffix", ["", "/00000000-0000-4000-8000-000000000000"])
async def test_every_counted_read_carries_the_limit_headers(
    client: AsyncClient, learn: Learn, reader: SignedIn, path_suffix: str
) -> None:
    response = await client.get(f"{MODULES}{path_suffix}", headers=auth(reader))

    assert response.status_code in {200, 404}  # a 404 is counted too: the query ran
    assert _limit(response) == ("300", "299")
    assert 1 <= int(response.headers["X-RateLimit-Reset"]) <= 60
    assert response.headers["Cache-Control"] == "no-store"
