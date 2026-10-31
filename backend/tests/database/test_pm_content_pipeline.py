"""The Prime Minister content through the real tooling, on the guarded test database.

Part V loaded and reviewed through the Part III review code; the Prime Minister role,
situations and written-decision rules loaded as drafts, approved, and linked. Every review
decision here is **synthetic** (``*@example.test``) and exists only in the rolled-back test
transaction: it proves the pipeline, never the content, and nothing is written to a
committed ledger.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article
from app.db.models.enums import VerificationStatus
from app.db.models.role_play import DecisionNode, Role, RolePlayScenario
from app.repositories.role_play_repo import RolePlayRepository
from app.services.role_play_assessment import linked_scenario
from scripts.part_iii.ledger import Checks as ArticleChecks
from scripts.part_iii.ledger import LedgerEntry
from scripts.part_iii.review import apply_reviews, plan_reviews
from scripts.part_iii.source import EXPECTED_SHA256
from scripts.part_v.artifact import combined_corpus, read_part_v_artifact
from scripts.part_v.load import apply_load as load_part_v
from scripts.part_v.load import plan_load as plan_part_v
from scripts.role_play import ledger as rp_ledger
from scripts.role_play import store as rp_store
from scripts.role_play.candidates import read_candidates as read_role_play
from scripts.scenario import ledger as sc_ledger
from scripts.scenario import store as sc_store
from scripts.scenario.candidates import read_candidates as read_scenarios
from tests.database.test_learn_load import load_part_iii
from tests.database.test_part_iii_load import REVIEWER
from tests.database.test_quiz_tools import reviewer, verify_articles

DOCS = Path(__file__).resolve().parents[3] / "docs" / "content-review"
CORPUS = combined_corpus()
PART_V = read_part_v_artifact()
ROLE_PLAY = read_role_play(CORPUS, DOCS / "role_play_pm_candidates.json")
SCENARIO = read_scenarios(CORPUS, DOCS / "scenario_pm_candidates.json")
NOW = datetime(2026, 10, 19, 12, 0, 0, tzinfo=UTC)
AT = "2026-10-19T10:00:00Z"


def article_decisions() -> list[LedgerEntry]:
    return [
        LedgerEntry(
            article=a.number,
            text_sha256=a.text_sha256,
            source_sha256=EXPECTED_SHA256,
            printed_pages=a.printed_pages,
            reviewer_email=REVIEWER,
            reviewed_at=AT,
            decision="approved",
            notes="Synthetic test decision.",
            checks=ArticleChecks(
                matches_printed_text=True,
                number_and_title_correct=True,
                nothing_added_or_left_out=True,
            ),
        )
        for a in PART_V.articles
    ]


async def part_v(session: AsyncSession) -> None:
    await load_part_v(session, PART_V, await plan_part_v(session, PART_V))
    plan = await plan_reviews(session, PART_V, article_decisions(), NOW)
    assert plan.problems == []
    await apply_reviews(session, plan, ledger_name="Part V")


async def ready(session: AsyncSession) -> None:
    await load_part_iii(session)
    await verify_articles(session, await reviewer(session))
    await part_v(session)


async def load_and_approve(session: AsyncSession) -> None:
    source = await rp_store.read_source(session, lock=True)
    assert source is not None
    await rp_store.apply_load(
        session, ROLE_PLAY, source, await rp_store.plan_load(session, ROLE_PLAY, source)
    )
    (rp,) = ROLE_PLAY.scenarios
    rp_decision = rp_ledger.ScenarioDecision(
        scenario_key=rp.scenario.scenario_key,
        review_sha256=rp.review_sha256,
        source_sha256=EXPECTED_SHA256,
        reviewer_email=REVIEWER,
        reviewed_at=AT,
        decision="approved",
        checks=rp_ledger.Checks(
            situations_fair_and_neutral=True,
            outcomes_match_cited_clauses=True,
            citations_and_pages_correct=True,
            nothing_reads_as_legal_advice=True,
        ),
        notes="Synthetic test decision.",
    )
    plan = await rp_store.plan_reviews(session, ROLE_PLAY, [rp_decision], source, NOW)
    assert plan.problems == []
    await rp_store.apply_reviews(session, ROLE_PLAY, plan)

    await sc_store.apply_load(
        session, SCENARIO, source, await sc_store.plan_load(session, SCENARIO, source)
    )
    (sc,) = SCENARIO.scenarios
    sc_decision = sc_ledger.ScenarioDecision(
        scenario_key=sc.scenario.scenario_key,
        review_sha256=sc.review_sha256,
        source_sha256=EXPECTED_SHA256,
        reviewer_email=REVIEWER,
        reviewed_at=AT,
        decision="approved",
        checks=sc_ledger.Checks(
            facts_neutral_and_complete=True,
            rules_match_cited_clauses=True,
            citations_and_pages_correct=True,
            nothing_reads_as_legal_advice=True,
        ),
        notes="Synthetic test decision.",
    )
    plan2 = await sc_store.plan_reviews(session, SCENARIO, [sc_decision], source, NOW)
    assert plan2.problems == []
    await sc_store.apply_reviews(session, SCENARIO, plan2)


async def test_part_v_loads_as_drafts_once_and_is_verified_only_by_review(
    session: AsyncSession,
) -> None:
    await load_part_iii(session)
    await reviewer(session)
    plan = await plan_part_v(session, PART_V)
    assert plan.ok and plan.inserts == ("52", "53", "74", "75", "76", "77", "78")
    await load_part_v(session, PART_V, plan)
    again = await plan_part_v(session, PART_V)
    assert again.inserts == () and len(again.unchanged) == 7
    drafts = (await session.scalars(select(Article).where(Article.part == "V"))).all()
    assert {a.verification_status for a in drafts} == {VerificationStatus.DRAFT}

    plan2 = await plan_reviews(session, PART_V, article_decisions(), NOW)
    await apply_reviews(session, plan2, ledger_name="Part V")
    statuses = (
        await session.scalars(select(Article.verification_status).where(Article.part == "V"))
    ).all()
    assert set(statuses) == {VerificationStatus.VERIFIED}


async def test_a_stale_part_v_decision_is_refused(session: AsyncSession) -> None:
    await load_part_iii(session)
    await reviewer(session)
    await load_part_v(session, PART_V, await plan_part_v(session, PART_V))
    stale = article_decisions()[0].model_copy(update={"text_sha256": "0" * 64})
    plan = await plan_reviews(session, PART_V, [stale], NOW)
    assert any("stale" in p for p in plan.problems)


async def test_nothing_is_served_or_linked_before_review(session: AsyncSession) -> None:
    await ready(session)
    source = await rp_store.read_source(session, lock=True)
    assert source is not None
    await rp_store.apply_load(
        session, ROLE_PLAY, source, await rp_store.plan_load(session, ROLE_PLAY, source)
    )
    await sc_store.apply_load(
        session, SCENARIO, source, await sc_store.plan_load(session, SCENARIO, source)
    )
    await sc_store.apply_links(session, await sc_store.plan_links(session, SCENARIO))
    assert await RolePlayRepository(session).served_scenarios() == []
    rp_id = await session.scalar(select(RolePlayScenario.id))
    assert rp_id is not None and await linked_scenario(session, rp_id) is None


async def test_the_reviewed_prime_minister_content_is_served_and_linked(
    session: AsyncSession,
) -> None:
    await ready(session)
    await load_and_approve(session)
    links = await sc_store.plan_links(session, SCENARIO)
    assert len(links.inserts) == 1 and links.waiting == []
    await sc_store.apply_links(session, links)
    assert (await sc_store.plan_links(session, SCENARIO)).unchanged == ["scn-pm-first-weeks"]

    served = await RolePlayRepository(session).served_scenarios()
    assert [s.title for s, _ in served] == ["First weeks as Prime Minister"]
    rp_id = served[0][0].id
    linked = await linked_scenario(session, rp_id)
    assert linked is not None and (linked.title or "").startswith("Prime Minister")

    role = await session.scalar(select(Role).where(Role.name == "Prime Minister"))
    assert role is not None and role.powers is not None and role.limitations is not None
    holders = {p.holder for p in role.powers.items}
    assert {"individual_office", "council_of_ministers", "president"} <= holders
    assert any(i.requires for i in role.limitations.items)

    from app.services.role_play_assessment import Situation

    situations = [
        Situation.from_state(n.state)
        for n in (
            await session.scalars(select(DecisionNode).where(DecisionNode.scenario_id == rp_id))
        )
        if n.state is not None
    ]
    sizes = [s for s in situations if s.established.get("current_ministers") == 60]
    assert sizes and all(s.established["house_members"] == 540 for s in sizes)
    assert all(d.key == "total_ministers_after" for s in sizes for d in s.derivations)
    assert all("total_ministers_after" not in s.established for s in situations)  # calculated
    duties = [s for s in situations if s.duties]
    assert len(duties) == 1 and len(duties[0].duties) == 2  # 78(b) and 78(c)
    source = await rp_store.read_source(session, lock=False)
    assert source is not None
    reload = await rp_store.plan_load(session, ROLE_PLAY, source)
    assert reload.unchanged == ["rp-prime-minister-first-weeks"]
