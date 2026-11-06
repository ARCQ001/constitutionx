"""Amendment Acts over the whole extracted collection — migration 0014 (proposed).

Each test runs in a rolled-back transaction on the guarded test database. The collection is the
committed extraction, loaded by the real loader as drafts; to serve it, the loader's **test-only**
fixture verification marks this run's drafts verified (``*_test`` databases only). That is a test
fixture, not a content review.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models.amendment import AmendmentAct
from app.db.models.enums import VerificationStatus
from app.db.models.identity import User
from app.repositories.amendment_repo import AmendmentRepository
from app.services.amendment_service import AmendmentService
from scripts.amendments.load import fixture_verify, load
from tests.database.factories import PLACEHOLDER_HASH

EXTRACTION = Path(__file__).parents[2] / "data" / "processed" / "amendment_acts.jsonl"
RECORDS = [json.loads(line) for line in EXTRACTION.read_text(encoding="utf-8").splitlines() if line]


async def _served(session: AsyncSession, keep_draft: int | None = None) -> AmendmentService:
    report, acts = await load(session, RECORDS)
    assert report.conflicts == [] and report.skipped == {}
    await fixture_verify(session, [a for a in acts if a.number != keep_draft])
    return AmendmentService(AmendmentRepository(session))


async def test_every_extracted_act_is_served_in_number_order(session: AsyncSession) -> None:
    service = await _served(session)
    acts = (await service.acts()).acts
    assert [a.number for a in acts] == sorted(r["number"] for r in RECORDS)
    assert len(acts) == len(RECORDS)
    assert all(a.sections >= 1 for a in acts)


async def test_a_draft_is_never_served(session: AsyncSession) -> None:
    service = await _served(session, keep_draft=44)
    assert 44 not in [a.number for a in (await service.acts()).acts]
    draft = await session.scalar(select(AmendmentAct).where(AmendmentAct.number == 44))
    assert draft is not None and draft.verification_status is VerificationStatus.DRAFT
    with pytest.raises(AppError):
        await service.act(draft.id)
    assert all(h.act.number != 44 for h in (await service.search("44")).hits)


async def test_an_act_keeps_its_sections_and_statement_apart(session: AsyncSession) -> None:
    service = await _served(session)
    by_number = {a.number: a for a in (await service.acts()).acts}
    for record in RECORDS:
        detail = await service.act(by_number[record["number"]].id)
        assert [s.number for s in detail.sections] == [s["number"] for s in record["sections"]]
        assert detail.text_sha256 == record["text_sha256"]
        assert detail.objects_and_reasons == record["objects_and_reasons"]
        if record["objects_and_reasons"]:
            assert record["objects_and_reasons"] not in detail.enacted_text
        assert detail.source.file_sha256 == record["file_sha256"]
    first = await service.act(by_number[1].id)
    assert first.previous is None and first.next is not None and first.next.number == 2


async def test_search_puts_the_exact_act_number_first(session: AsyncSession) -> None:
    service = await _served(session)
    for query in ("44", "44th", "44th amendment"):
        hits = (await service.search(query)).hits
        assert hits and hits[0].act.number == 44 and hits[0].match == "number"
    assert all(h.match != "number" for h in (await service.search("article 21")).hits)


async def test_bookmarks_are_idempotent_and_removable(session: AsyncSession) -> None:
    service = await _served(session)
    user = User(email=f"{uuid.uuid4()}@example.invalid", password_hash=PLACEHOLDER_HASH)
    session.add(user)
    await session.flush()
    user_id = user.id  # read before the service's commits expire the row
    act = (await service.acts()).acts[0]
    one = await service.add_bookmark(user_id, act.id)
    two = await service.add_bookmark(user_id, act.id)
    assert one.created_at == two.created_at
    assert [b.act.id for b in await service.bookmarks(user_id)] == [act.id]
    await service.remove_bookmark(user_id, act.id)
    await service.remove_bookmark(user_id, act.id)
    assert await service.bookmarks(user_id) == []


async def test_reloading_the_same_extraction_changes_nothing(session: AsyncSession) -> None:
    await _served(session)
    report, acts = await load(session, RECORDS)
    assert acts == [] and report.unchanged == sorted(r["number"] for r in RECORDS)
