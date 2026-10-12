"""``POST /progress/events``, ``GET /progress``, ``GET /gamification/summary`` against the
real database and Redis — §23, §24, REQ-API-009, REQ-CACHE-008, REQ-XP-003 to REQ-XP-006.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import update

from app.db.models.enums import VerificationStatus
from app.db.models.identity import User
from app.domain.gamification.xp_table import FIRST_AWARD, REPEAT_AWARD, REPEAT_DAILY_CAP, Activity
from app.repositories.gamification_repo import GamificationRepository
from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.learn.conftest import Learn
from tests.progress.conftest import (
    NOW,
    PROGRESS,
    SUMMARY,
    assert_reconciled,
    event,
    items,
    key,
    ledger,
    pin_clock,
    post_event,
    totals,
)

NOT_FOUND = "RESOURCE_NOT_FOUND"


async def test_a_first_completion_is_recorded_awarded_and_reconciled(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module = await learn.module(1)

    response = await post_event(client, reader, event(module))

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["meta"] == {"replayed": False}
    data = body["data"]
    assert (data["content_type"], data["status"]) == ("learn_module", "completed")
    assert data["xp_awarded"] == data["xp_total"] == FIRST_AWARD[Activity.LESSON]
    assert data["streak_days"] == 1
    (item,) = await items(learn.database, reader.user_id)
    assert (item["content_type"], item["content_id"]) == ("learning_module", module)
    (row,) = await ledger(learn.database, reader.user_id)
    assert (row["event_type"], row["xp_amount"]) == (
        "lesson_completed",
        FIRST_AWARD[Activity.LESSON],
    )
    assert await assert_reconciled(learn.database, reader.user_id) == FIRST_AWARD[Activity.LESSON]


async def test_a_repeated_key_returns_the_original_result_and_changes_nothing(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module, headers = await learn.module(1), key()
    body = event(module)
    first = await post_event(client, reader, body, headers)

    again = await post_event(client, reader, body, headers)

    assert again.status_code == 200
    assert again.json()["data"] == first.json()["data"]
    assert again.json()["meta"] == {"replayed": True}
    assert len(await ledger(learn.database, reader.user_id)) == 1


async def test_the_key_with_another_payload_is_409_and_changes_nothing(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module, other, headers = await learn.module(1), await learn.module(2), key()
    await post_event(client, reader, event(module), headers)

    response = await post_event(client, reader, event(other), headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    assert len(await items(learn.database, reader.user_id)) == 1


@pytest.mark.parametrize(
    "status", [VerificationStatus.DRAFT, VerificationStatus.IN_REVIEW, VerificationStatus.RETIRED]
)
async def test_unserved_or_absent_content_is_404_and_writes_nothing(
    client: AsyncClient, learn: Learn, reader: SignedIn, status: VerificationStatus
) -> None:
    draft = await learn.module(1, status=status)
    draft_article = await learn.articles.article("14", status=status)

    for body in (
        event(draft),
        event(uuid.uuid4()),
        event(draft_article, content="article"),
        event(uuid.uuid4(), content="article"),
    ):
        response = await post_event(client, reader, body)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == NOT_FOUND
        assert "Fixture" not in response.text

    assert await items(learn.database, reader.user_id) == []
    assert await ledger(learn.database, reader.user_id) == []
    assert await totals(learn.database, reader.user_id) is None


async def test_a_superseded_article_is_404(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    newer = await learn.articles.article("15")
    older = await learn.articles.article(
        "15", superseded_by_id=newer, source_id=await learn.articles.source("old")
    )

    assert (await post_event(client, reader, event(older, content="article"))).status_code == 404
    assert (await post_event(client, reader, event(newer, content="article"))).status_code == 200


async def test_a_late_started_never_undoes_a_completion(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    article = await learn.articles.article("14")
    done = (await post_event(client, reader, event(article, content="article"))).json()["data"]

    late = await post_event(client, reader, event(article, event_type="started", content="article"))

    assert late.json()["data"]["status"] == "completed"
    assert late.json()["data"]["completed_at"] == done["completed_at"]
    assert late.json()["data"]["xp_awarded"] == 0
    (item,) = await items(learn.database, reader.user_id)
    assert item["status"] == "completed"


async def test_started_then_completed_moves_forward_with_one_full_award(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module = await learn.module(1)

    started = await post_event(client, reader, event(module, event_type="started"))
    completed = await post_event(client, reader, event(module))

    assert (started.json()["data"]["status"], started.json()["data"]["xp_awarded"]) == (
        "in_progress",
        0,
    )
    assert completed.json()["data"]["xp_awarded"] == FIRST_AWARD[Activity.LESSON]


async def test_completing_again_earns_the_reduced_award_once_a_day(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    module = await learn.module(1)
    await post_event(client, reader, event(module))

    second = await post_event(client, reader, event(module))
    third = await post_event(client, reader, event(module))

    assert second.json()["data"]["xp_awarded"] == REPEAT_AWARD[Activity.LESSON]
    assert third.json()["data"]["xp_awarded"] == 0  # same activity, same local day
    total = await assert_reconciled(learn.database, reader.user_id)
    assert total == FIRST_AWARD[Activity.LESSON] + REPEAT_AWARD[Activity.LESSON]


async def test_repeat_awards_stop_at_the_daily_cap(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    pin_clock(app, lambda: NOW)
    articles = [await learn.articles.article(str(n)) for n in range(14, 14 + REPEAT_DAILY_CAP + 3)]
    for article in articles:
        await post_event(client, reader, event(article, content="article"))
    repeats = [
        (await post_event(client, reader, event(a, content="article"))).json()["data"]["xp_awarded"]
        for a in articles
    ]

    assert sum(repeats) == REPEAT_DAILY_CAP
    await assert_reconciled(learn.database, reader.user_id)


async def test_the_streak_follows_the_profile_s_local_day(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    """UTC+05:30: 18:29 UTC is 23:59 local; 18:31 UTC is the next local day."""
    await execute(
        learn.database,
        update(User).where(User.id == reader.user_id).values(timezone_offset_minutes=330),
    )
    module, other = await learn.module(1), await learn.module(2)
    instant = {"now": NOW.replace(hour=18, minute=29)}
    pin_clock(app, lambda: instant["now"])

    late = await post_event(client, reader, event(module))
    instant["now"] = instant["now"] + timedelta(minutes=2)
    next_day = await post_event(client, reader, event(other))

    assert late.json()["data"]["streak_days"] == 1
    assert next_day.json()["data"]["streak_days"] == 2
    stored = await totals(learn.database, reader.user_id)
    assert stored is not None and str(stored["last_activity_date"]) == "2026-10-13"


async def test_a_failure_after_the_award_rolls_everything_back(
    client: AsyncClient, learn: Learn, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-XP-005: the progress row, the ledger row and the total commit together or not."""
    module = await learn.module(1)

    async def fail(*_: object, **__: object) -> None:
        raise RuntimeError("injected after the ledger insert")

    monkeypatch.setattr(GamificationRepository, "save_totals", fail)
    response = await post_event(client, reader, event(module))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "injected" not in response.text
    assert await items(learn.database, reader.user_id) == []
    assert await ledger(learn.database, reader.user_id) == []
    assert await totals(learn.database, reader.user_id) is None


# ------------------------------------------------------------------ reads


async def test_the_progress_list_is_the_caller_s_own_bounded_and_filterable(
    client: AsyncClient, learn: Learn, reader: SignedIn, database: SecretStr
) -> None:
    other = await sign_in(client, database, "other@example.org")
    module, article = await learn.module(1), await learn.articles.article("14")
    await post_event(client, reader, event(module))
    await post_event(client, reader, event(article, content="article"))
    await post_event(client, other, event(module))

    mine = await client.get(PROGRESS, headers=auth(reader))
    modules = await client.get(
        PROGRESS, params={"content_type": "learn_module"}, headers=auth(reader)
    )
    paged = await client.get(PROGRESS, params={"page_size": 1}, headers=auth(reader))
    theirs = await client.get(PROGRESS, headers=auth(other))

    assert mine.status_code == 200
    assert {i["content_id"] for i in mine.json()["data"]} == {str(module), str(article)}
    assert [i["content_type"] for i in modules.json()["data"]] == ["learn_module"]
    assert paged.json()["meta"] == {"page": 1, "page_size": 1, "total": 2, "has_next": True}
    assert [i["content_id"] for i in theirs.json()["data"]] == [str(module)]
    assert set(mine.json()["data"][0]) == {
        "content_type",
        "content_id",
        "status",
        "score",
        "completed_at",
        "updated_at",
    }


async def test_empty_states_are_zeros_and_an_empty_page(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    progress = await client.get(PROGRESS, headers=auth(reader))
    summary = await client.get(SUMMARY, headers=auth(reader))

    assert progress.json() == {
        "data": [],
        "meta": {"page": 1, "page_size": 20, "total": 0, "has_next": False},
    }
    assert summary.json() == {
        "data": {"xp_total": 0, "streak_days": 0, "last_activity_date": None},
        "meta": {},
    }


async def test_the_summary_reports_the_ledger_total(
    client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await post_event(client, reader, event(await learn.module(1)))
    await post_event(client, reader, event(await learn.articles.article("14"), content="article"))

    summary = (await client.get(SUMMARY, headers=auth(reader))).json()["data"]

    assert summary["xp_total"] == await assert_reconciled(learn.database, reader.user_id)
    assert summary["streak_days"] == 1


async def test_the_progress_list_costs_the_same_statements_whatever_its_size(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    await post_event(client, reader, event(await learn.module(1)))
    with statements(app) as one:
        assert (await client.get(PROGRESS, headers=auth(reader))).status_code == 200
    for order in range(2, 8):
        await post_event(client, reader, event(await learn.module(order)))
    with statements(app) as many:
        assert (await client.get(PROGRESS, headers=auth(reader))).status_code == 200

    assert len(many) == len(one)


async def test_editing_the_timezone_cannot_reopen_the_repeat_cap(
    app: FastAPI, client: AsyncClient, learn: Learn, reader: SignedIn
) -> None:
    pin_clock(app, lambda: NOW)
    articles = [await learn.articles.article(str(n)) for n in range(14, 14 + REPEAT_DAILY_CAP + 2)]
    for article in articles:
        await post_event(client, reader, event(article, content="article"))
    for article in articles[:REPEAT_DAILY_CAP]:
        await post_event(client, reader, event(article, content="article"))
    for offset in (840, -720):  # at 09:30 UTC: 23:30 the same date, then the day before
        await execute(
            learn.database,
            update(User).where(User.id == reader.user_id).values(timezone_offset_minutes=offset),
        )
        extra = await post_event(client, reader, event(articles[-1], content="article"))
        assert extra.json()["data"]["xp_awarded"] == 0

    rows = await ledger(learn.database, reader.user_id)
    assert sum(r["xp_amount"] for r in rows if r["event_type"] == "article_revisited") == (
        REPEAT_DAILY_CAP
    )
