"""Role Play candidates on a migrated database: draft loading and owner review — ADR 0015 D1,
REQ-CNT-005/006/009, REQ-REV-002–005.

Every test runs in one transaction that is rolled back (the ``session`` fixture). Part III is
loaded by its own loader and verified directly. The candidates are the committed drafts;
reviewer accounts and decisions are synthetic (``*@example.test``) — never the Content
Reviewer's, and never written to the committed ledger.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentReview
from app.db.models.enums import ContentType, UserStatus, VerificationStatus
from app.db.models.role_play import DecisionOutcome, Role, RolePlayScenario
from app.repositories.role_play_repo import RolePlayRepository
from scripts.part_iii.source import EXPECTED_SHA256
from scripts.role_play.candidates import CandidateSet, read_candidates
from scripts.role_play.ledger import Checks, ScenarioDecision
from scripts.role_play.store import (
    apply_load,
    apply_reviews,
    plan_load,
    plan_reviews,
    read_source,
)
from tests.database.test_learn_load import PART_III, load_part_iii
from tests.database.test_quiz_tools import reviewer, verify_articles

CANDIDATES: CandidateSet = read_candidates(PART_III)
ARREST = "rp-arrest-article-22"
NOW = datetime(2026, 10, 17, 12, 0, 0, tzinfo=UTC)
ALL_TRUE = Checks(
    situations_fair_and_neutral=True,
    outcomes_match_cited_clauses=True,
    citations_and_pages_correct=True,
    nothing_reads_as_legal_advice=True,
)


def decision(key: str = ARREST, outcome: str = "approved", **changes: object) -> ScenarioDecision:
    values: dict[str, object] = {
        "scenario_key": key,
        "review_sha256": CANDIDATES.by_key()[key].review_sha256,
        "source_sha256": EXPECTED_SHA256,
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-10-17T10:00:00Z",
        "decision": outcome,
        "checks": ALL_TRUE,
        "notes": "Synthetic test decision.",
        **changes,
    }
    return ScenarioDecision.model_validate(values)


async def load(session: AsyncSession) -> int:
    session.expire_all()
    source = await read_source(session, lock=True)
    assert source is not None
    return await apply_load(
        session, CANDIDATES, source, await plan_load(session, CANDIDATES, source)
    )


async def review(session: AsyncSession, entries: list[ScenarioDecision]) -> tuple[int, list[str]]:
    session.expire_all()
    source = await read_source(session, lock=True)
    assert source is not None
    plan = await plan_reviews(session, CANDIDATES, entries, source, NOW)
    if plan.problems:
        return 0, plan.problems
    return await apply_reviews(session, CANDIDATES, plan), []


async def ready(session: AsyncSession) -> uuid.UUID:
    await load_part_iii(session)
    reviewer_id = await reviewer(session)
    await verify_articles(session, reviewer_id)
    return reviewer_id


async def test_loading_inserts_drafts_once_and_serves_nothing(session: AsyncSession) -> None:
    await ready(session)

    assert await load(session) == 2
    assert await load(session) == 0  # unchanged on a second run
    statuses = (await session.execute(select(RolePlayScenario.verification_status))).scalars()
    assert set(statuses) == {VerificationStatus.DRAFT}
    assert await RolePlayRepository(session).served_scenarios() == []
    outcomes = (await session.execute(select(DecisionOutcome))).scalars().all()
    assert outcomes and all(o.citations.citations for o in outcomes)  # REQ-RP-006
    pages = {c.page for o in outcomes for c in o.citations.citations}
    # printed pages of 15(2), 15(2)(b), 17, 22(1), 22(2)/(3)
    assert pages == {6, 7, 9, 11, 12}


async def test_an_approval_serves_the_scenario_and_its_role_with_history(
    session: AsyncSession,
) -> None:
    reviewer_id = await ready(session)
    await load(session)

    applied, problems = await review(session, [decision()])

    assert (applied, problems) == (1, [])
    served = await RolePlayRepository(session).served_scenarios()
    assert [s.title for s, _ in served] == ["An arrest at the station"]
    scenario, role = served[0]
    assert (scenario.reviewer_id, role.reviewer_id) == (reviewer_id, reviewer_id)
    rows = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(ContentReview.content_type.in_([ContentType.ROLE, ContentType.ROLE_PLAY_SCENARIO]))
    )
    assert rows == 4  # submitted + approved, for the scenario and for its role
    again, _ = await review(session, [decision()])
    assert again == 0  # already applied: nothing written


async def test_rejection_then_a_later_approval(session: AsyncSession) -> None:
    await ready(session)
    await load(session)
    rejected = decision(outcome="rejected", checks=ALL_TRUE.model_copy(update={}))
    later = decision(reviewed_at="2026-10-17T11:00:00Z")

    assert (await review(session, [rejected]))[0] == 1
    status = await session.scalar(
        select(RolePlayScenario.verification_status).where(
            RolePlayScenario.title == "An arrest at the station"
        )
    )
    assert status == VerificationStatus.REJECTED
    assert (await review(session, [rejected, later]))[0] == 1
    assert len(await RolePlayRepository(session).served_scenarios()) == 1


async def test_problems_refuse_every_decision(session: AsyncSession) -> None:
    await ready(session)
    await load(session)

    unchecked = decision(checks=ALL_TRUE.model_copy(update={"citations_and_pages_correct": False}))
    stale = decision(review_sha256="0" * 64)
    unknown_reviewer = decision(reviewer_email="nobody@example.test")

    for entry in (unchecked, stale, unknown_reviewer):
        applied, problems = await review(session, [entry])
        assert applied == 0 and problems
    assert await RolePlayRepository(session).served_scenarios() == []


async def test_a_disabled_reviewer_or_unverified_article_refuses(session: AsyncSession) -> None:
    await load_part_iii(session)
    await reviewer(session, UserStatus.DISABLED)
    await load(session)

    _, problems = await review(session, [decision()])

    assert any("not an active account" in p for p in problems)
    assert any("not verified" in p for p in problems)
    roles = (await session.execute(select(Role.verification_status))).scalars()
    assert set(roles) == {VerificationStatus.DRAFT}


async def test_a_changed_draft_is_superseded_only_when_asked_and_never_once_reviewed(
    session: AsyncSession,
) -> None:
    await ready(session)
    await load(session)
    old = await session.scalar(
        select(RolePlayScenario).where(RolePlayScenario.title == "An arrest at the station")
    )
    assert old is not None
    old.description = "An earlier draft."  # an older load of the same title and version
    await session.flush()
    session.expire_all()
    source = await read_source(session, lock=True)
    assert source is not None

    refused = await plan_load(session, CANDIDATES, source)
    plan = await plan_load(session, CANDIDATES, source, supersede_drafts=True)

    assert refused.conflicts and not refused.inserts
    assert (plan.inserts, plan.supersedes, plan.conflicts) == ([ARREST], [ARREST], [])
    assert await apply_load(session, CANDIDATES, source, plan) == 1
    rows = (
        (
            await session.execute(
                select(RolePlayScenario).where(RolePlayScenario.title == "An arrest at the station")
            )
        )
        .scalars()
        .all()
    )
    kept = next(r for r in rows if r.id == old.id)
    new = next(r for r in rows if r.id != old.id)
    assert (kept.description, kept.version) == (
        "An earlier draft.",
        f"1-superseded-{old.id.hex[:8]}",
    )
    assert kept.verification_status == VerificationStatus.DRAFT
    assert (new.version, new.supersedes_id) == ("1", old.id)
    assert (await review(session, [decision()]))[0] == 1
    served = await RolePlayRepository(session).served_scenarios()
    assert [s.id for s, _ in served] == [new.id]

    new.description = "Edited after review."
    await session.flush()
    session.expire_all()
    again = await plan_load(session, CANDIDATES, source, supersede_drafts=True)
    assert again.conflicts and not again.inserts  # a reviewed row is never superseded here
