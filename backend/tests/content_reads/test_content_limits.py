"""The shared "Content reads" limit — §9.6 (REQ-API-010), §9.8; ADR 0012;
ADR 0011 (B12, C6).

Every content read, Articles included, counts against one bucket per user:
300 per minute. A refusal is 429 with ``Retry-After``; Redis out of reach is
503 with nothing internal in the body.
"""

from __future__ import annotations

from httpx import AsyncClient, Response
from pydantic import SecretStr

from tests.articles.conftest import ARTICLES, auth
from tests.auth.conftest import REFUSED_REDIS_URL, AppFactory, ClientFactory, SignedIn
from tests.content_reads.conftest import RESOURCES, Content, Resource
from tests.database.conftest import settings_for

LIMIT = 300


def _limit(response: Response) -> tuple[str | None, str | None]:
    return response.headers.get("X-RateLimit-Limit"), response.headers.get("X-RateLimit-Remaining")


async def test_one_bucket_of_300_a_minute_spans_every_content_read(
    client: AsyncClient, content: Content, reader: SignedIn
) -> None:
    rows = {r.name: await content.add(r, "Fixture A") for r in RESOURCES}
    paths = [r.path for r in RESOURCES] + [f"{r.path}/{rows[r.name]}" for r in RESOURCES]
    remaining = []
    for n in range(LIMIT):
        response = await client.get(paths[n % len(paths)], headers=auth(reader))
        assert response.status_code == 200
        remaining.append(_limit(response))

    refused = [await client.get(path, headers=auth(reader)) for path in [*paths, ARTICLES]]

    assert remaining == [("300", str(n)) for n in range(LIMIT - 1, -1, -1)]
    for response in refused:
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "RATE_LIMITED"
        assert 1 <= int(response.headers["Retry-After"]) <= 60
        assert "Fixture" not in response.text


async def test_unreachable_redis_is_503_with_nothing_internal(
    app_for: AppFactory,
    client_for: ClientFactory,
    database: SecretStr,
    content: Content,
    resource: Resource,
    reader: SignedIn,
) -> None:
    broken = client_for(app_for(settings_for(database, REFUSED_REDIS_URL)))

    response = await broken.get(resource.path, headers=auth(reader))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    for detail in ("redis", "Redis", "127.0.0.1", ":9"):
        assert detail not in response.text


async def test_list_and_404_detail_are_both_counted(
    client: AsyncClient, content: Content, resource: Resource, reader: SignedIn
) -> None:
    listed = await client.get(resource.path, headers=auth(reader))
    missing = await client.get(
        f"{resource.path}/00000000-0000-4000-8000-000000000000", headers=auth(reader)
    )

    assert (listed.status_code, missing.status_code) == (200, 404)
    assert _limit(listed) == ("300", "299")
    assert _limit(missing) == ("300", "298")
    assert 1 <= int(missing.headers["X-RateLimit-Reset"]) <= 60
