"""Scenario Engine candidates on a migrated database: draft loading and owner review — D7,
REQ-CNT-005/006/009, REQ-REV-002–005.

Every test runs in one transaction that is rolled back (the ``session`` fixture). Part III is
loaded by its own loader and verified directly. The candidates are the committed drafts;
reviewer accounts and decisions are synthetic (``*@example.test``) — never the Content
Reviewer's, and never written to the committed ledger.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models.content import ContentReview
from app.db.models.enums import ContentType, UserStatus, VerificationStatus
from app.db.models.scenario import Scenario, ScenarioRule, ScenarioRuleStatus
from app.schemas.jsonb.scenario import RequiredFacts, RuleCondition
from app.services.scenario_service import ScenarioService
from scripts.part_iii.source import EXPECTED_SHA256
from scripts.scenario.candidates import CandidateSet, read_candidates
from scripts.scenario.ledger import Checks, ScenarioDecision
from scripts.scenario.store import (
    apply_load,
    apply_reviews,
    plan_load,
    plan_reviews,
    read_source,
)
from tests.database.test_learn_load import PART_III, load_part_iii
from tests.database.test_quiz_tools import reviewer, verify_articles

CANDIDATES: CandidateSet = read_candidates(PART_III)
ARREST = "scn-arrest-article-22"
TITLE = "Arrested and held at a police station"
NOW = datetime(2026, 10, 19, 12, 0, 0, tzinfo=UTC)
ALL_TRUE = Checks(
    facts_neutral_and_complete=True,
    rules_match_cited_clauses=True,
    citations_and_pages_correct=True,
    nothing_reads_as_legal_advice=True,
)


def decision(outcome: str = "approved", **changes: object) -> ScenarioDecision:
    values: dict[str, object] = {
        "scenario_key": ARREST,
        "review_sha256": CANDIDATES.by_key()[ARREST].review_sha256,
        "source_sha256": EXPECTED_SHA256,
        "reviewer_email": "reviewer@example.test",
        "reviewed_at": "2026-10-19T10:00:00Z",
        "decision": outcome,
        "checks": ALL_TRUE,
        "notes": "Synthetic test decision.",
        **changes,
    }
    return ScenarioDecision.model_validate(values)


def service(session: AsyncSession, settings: Settings) -> ScenarioService:
    enabled = settings.model_copy(update={"scenario_ai_enabled": True})
    return ScenarioService(session, enabled, cast(Any, None), None)  # listing needs neither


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


async def add_unreviewed_rule(session: AsyncSession) -> None:
    """A rule nobody reviewed, as a hand-inserted draft would be."""
    scenario_id = await session.scalar(select(Scenario.id).where(Scenario.title == TITLE))
    template = await session.scalar(select(ScenarioRule).limit(1))
    assert scenario_id is not None and template is not None
    session.add(
        ScenarioRule(
            scenario_id=scenario_id,
            condition=RuleCondition.model_validate(
                {"all": [{"fact": "arrested", "op": "eq", "value": True}], "any": []}
            ),
            action="Holding the person indefinitely",
            status=ScenarioRuleStatus.PERMITTED,
            explanation="Unreviewed.",
            citation=template.citation,
            required_facts=RequiredFacts.model_validate(
                {"facts": [{"key": "arrested", "question": "Unreviewed question?"}]}
            ),
            priority=1,
            version="2",
        )
    )
    await session.flush()


async def test_loading_inserts_drafts_once_and_serves_nothing(
    session: AsyncSession, settings: Settings
) -> None:
    await ready(session)

    assert await load(session) == 1
    assert await load(session) == 0  # unchanged on a second run
    scenarios = (await session.execute(select(Scenario.verification_status))).scalars()
    rules = (await session.execute(select(ScenarioRule))).scalars().all()
    assert set(scenarios) == {VerificationStatus.DRAFT}
    assert len(rules) == 3 and {r.verification_status for r in rules} == {VerificationStatus.DRAFT}
    assert {r.citation.page for r in rules} == {11, 12}  # printed pages of 22(1), 22(2)
    assert {r.citation.clause for r in rules} == {"(1)", "(2)"}
    journey = [
        f.question
        for r in rules
        for f in (r.required_facts.facts if r.required_facts else [])
        if f.key == "custody_over_24h"
    ]
    assert journey and all("journey" in q for q in journey)
    assert await service(session, settings).served_list() == []


async def test_an_approval_serves_the_scenario_with_every_rule_and_history(
    session: AsyncSession, settings: Settings
) -> None:
    reviewer_id = await ready(session)
    await load(session)

    applied, problems = await review(session, [decision()])

    assert (applied, problems) == (1, [])
    served = await service(session, settings).served_list()
    assert [s.title for s in served] == [TITLE]
    rules = (await session.execute(select(ScenarioRule))).scalars().all()
    assert {(r.verification_status, r.reviewer_id) for r in rules} == {
        (VerificationStatus.VERIFIED, reviewer_id)
    }
    rows = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(ContentReview.content_type.in_([ContentType.SCENARIO, ContentType.SCENARIO_RULE]))
    )
    assert rows == 8  # submitted + approved, for the scenario and each of its three rules
    again, _ = await review(session, [decision()])
    assert again == 0  # already applied: nothing written


async def test_an_unreviewed_rule_is_never_served_and_blocks_further_decisions(
    session: AsyncSession, settings: Settings
) -> None:
    await ready(session)
    await load(session)
    await review(session, [decision()])

    await add_unreviewed_rule(session)

    scenario_id = await session.scalar(select(Scenario.id).where(Scenario.title == TITLE))
    assert scenario_id is not None
    detail = await service(session, settings).detail(scenario_id)
    assert "Unreviewed question?" not in detail.fact_questions  # only verified rules are used
    source = await read_source(session, lock=False)
    assert source is not None
    plan = await plan_load(session, CANDIDATES, source)
    assert plan.conflicts  # the stored scenario no longer matches what was reviewed
    later = decision(reviewed_at="2026-10-19T11:00:00Z")
    _, problems = await review(session, [decision(), later])
    assert problems


async def test_an_unreviewed_rule_added_before_review_refuses_the_approval(
    session: AsyncSession, settings: Settings
) -> None:
    await ready(session)
    await load(session)
    await add_unreviewed_rule(session)

    applied, problems = await review(session, [decision()])

    assert applied == 0 and any("stored differently" in p for p in problems)
    assert await service(session, settings).served_list() == []


async def test_problems_refuse_every_decision(session: AsyncSession, settings: Settings) -> None:
    await ready(session)
    await load(session)

    unchecked = decision(checks=ALL_TRUE.model_copy(update={"rules_match_cited_clauses": False}))
    stale = decision(review_sha256="0" * 64)
    unknown_reviewer = decision(reviewer_email="nobody@example.test")
    wrong_source = decision(source_sha256="1" * 64)

    for entry in (unchecked, stale, unknown_reviewer, wrong_source):
        applied, problems = await review(session, [entry])
        assert applied == 0 and problems
    assert await service(session, settings).served_list() == []


async def test_a_disabled_reviewer_or_unverified_article_refuses(session: AsyncSession) -> None:
    await load_part_iii(session)
    await reviewer(session, UserStatus.DISABLED)
    await load(session)

    _, problems = await review(session, [decision()])

    assert any("not an active account" in p for p in problems)
    assert any("not verified" in p for p in problems)
    statuses = (await session.execute(select(ScenarioRule.verification_status))).scalars()
    assert set(statuses) == {VerificationStatus.DRAFT}
