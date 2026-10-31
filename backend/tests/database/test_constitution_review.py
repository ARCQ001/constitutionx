"""Applying the whole-Constitution review ledger — ADR 0019.

Each test runs in a rolled-back transaction on the guarded test database, over the committed
extraction and explanation drafts loaded by the real loaders, as drafts. The decisions here are
built in the test and say so in their notes; they are fixtures, not the owner's decisions.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import ArticleSourceDetail
from app.db.models.content import Article
from app.db.models.enums import VerificationStatus
from app.repositories.constitution_repo import ConstitutionRepository
from app.services.constitution_service import ConstitutionService
from scripts.constitution.explanations import plan_and_load, read_drafts
from scripts.constitution.load import apply_load, plan_load, read_corpus
from scripts.constitution.review import (
    CHECKS,
    ConstitutionDecision,
    ReviewPlan,
    apply_reviews,
    expected_review_sha256,
    plan_reviews,
)
from scripts.part_iii import load as part_iii_load
from scripts.part_iii.artifact import read_artifact
from scripts.part_iii.source import EXPECTED_SHA256
from tests.database import factories

CORPUS = read_corpus()
RECORDS = {r["key"]: r for r in CORPUS.records}
DRAFTS, _ = read_drafts()
BY_KEY = {d.key: d for d in DRAFTS}
NOW = datetime(2026, 10, 28, 12, tzinfo=UTC)


async def _drafts(session: AsyncSession) -> str:
    """Part III verified (as the demo holds it), everything else loaded as drafts; a reviewer."""
    artifact = read_artifact()
    await part_iii_load.apply_load(
        session, artifact, await part_iii_load.plan_load(session, artifact)
    )
    for row in (await session.execute(select(Article))).scalars():
        row.verification_status = VerificationStatus.VERIFIED
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    await plan_and_load(session, DRAFTS, apply=True)
    return (await factories.user(session)).email


def _decision(target: str, key: str, reviewer: str, **override: Any) -> ConstitutionDecision:
    record = RECORDS[key]
    fields: dict[str, Any] = {
        "target": target,
        "key": key,
        "text_sha256": record["text_sha256"],
        "review_sha256": expected_review_sha256(target, record, BY_KEY),
        "source_sha256": EXPECTED_SHA256,
        "reviewer_email": reviewer,
        "reviewed_at": "2026-10-28T10:00:00Z",
        "decision": "approved",
        "notes": "Test fixture decision, not the owner's.",
        "checks": dict.fromkeys(CHECKS[target], True),
    }
    return ConstitutionDecision(**{**fields, **override})


async def _plan(session: AsyncSession, *entries: ConstitutionDecision) -> ReviewPlan:
    return await plan_reviews(session, entries, CORPUS, DRAFTS, NOW)


async def test_an_approved_batch_is_served_and_nothing_else(session: AsyncSession) -> None:
    reviewer = await _drafts(session)
    entries = [
        *(_decision("text", k, reviewer) for k in ("preamble", "part:I", "article:1")),
        _decision("explanation", "article:1", reviewer),
    ]
    plan = await _plan(session, *entries)
    assert plan.problems == []
    assert await apply_reviews(session, plan) == 4
    service = ConstitutionService(ConstitutionRepository(session))
    outline = await service.outline()
    keys = {item.key for item in outline.items}
    assert {"preamble", "part:I", "article:1", "article:21"} <= keys
    assert "article:2" not in keys and "schedule:first" not in keys
    by_key = {item.key: item for item in outline.items}
    assert by_key["part:I"].id is not None  # the reviewed unit itself
    assert by_key["part:III"].id is None  # its unit is a draft: a heading from the Articles
    assert by_key["article:21"].depth >= 1
    first = next(i for i in outline.items if i.key == "article:1")
    assert first.has_explanation and first.id is not None
    explained = await service.explanation(first.id)
    assert explained.body == BY_KEY["article:1"].body
    preamble = next(i for i in outline.items if i.key == "preamble")
    assert not preamble.has_explanation  # its explanation was not decided
    again = await _plan(session, *entries)
    assert again.problems == [] and all(d.applied for d in again.decisions)


async def test_an_explanation_or_layout_waits_for_its_text(session: AsyncSession) -> None:
    reviewer = await _drafts(session)
    early = [
        _decision("explanation", "article:2", reviewer),
        _decision("layout", "article:60", reviewer),
    ]
    plan = await _plan(session, *early)
    assert plan.problems == [] and plan.decisions == [] and len(plan.waiting) == 2
    plan = await _plan(session, *early, _decision("text", "article:2", reviewer))
    assert plan.problems == [] and len(plan.waiting) == 2  # listed before the text: next run
    assert await apply_reviews(session, plan) == 1  # the text
    plan = await _plan(session, *early, _decision("text", "article:2", reviewer))
    assert plan.waiting == ["entry 2 (layout article:60)"]  # article 60's text is a draft
    assert await apply_reviews(session, plan) == 1  # article 2's explanation


async def test_a_stale_decision_or_a_changed_stored_record_is_refused(
    session: AsyncSession,
) -> None:
    reviewer = await _drafts(session)
    stale = _decision("text", "article:2", reviewer, review_sha256="0" * 64)
    plan = await _plan(session, stale)
    assert any("stale: the text has changed" in p for p in plan.problems)
    article = (await session.execute(select(Article).where(Article.number == "3"))).scalar_one()
    detail = (
        await session.execute(
            select(ArticleSourceDetail).where(ArticleSourceDetail.article_id == article.id)
        )
    ).scalar_one()
    detail.contents_title = "Changed after the review"
    await session.flush()
    plan = await _plan(session, _decision("text", "article:3", reviewer))
    assert plan.problems == [
        "entry 1 (text article:3): stale: the stored record is not the reviewed one"
    ]


async def test_a_structured_layout_is_served_only_once_that_layout_is_approved(
    session: AsyncSession,
) -> None:
    reviewer = await _drafts(session)
    service = ConstitutionService(ConstitutionRepository(session))
    plan = await _plan(session, _decision("text", "article:60", reviewer))
    await apply_reviews(session, plan)
    article = (await session.execute(select(Article).where(Article.number == "60"))).scalar_one()
    reading = await service.article(article.id)
    assert reading.layout == "lines" and reading.structure is None
    plan = await _plan(session, _decision("layout", "article:60", reviewer))
    assert plan.problems == []
    await apply_reviews(session, plan)
    reading = await service.article(article.id)
    assert reading.layout == "structured" and reading.structure is not None


async def test_verified_part_iii_text_is_not_decided_again(session: AsyncSession) -> None:
    reviewer = await _drafts(session)
    plan = await _plan(session, _decision("text", "article:14", reviewer))
    assert plan.problems == [
        "entry 1 (text article:14): already verified; a new version needs a new decision"
    ]
