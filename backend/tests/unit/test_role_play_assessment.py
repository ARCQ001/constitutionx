"""Written Role Play decisions — ADR 0018; §19 with the §17/§18 Scenario Engine.

The committed Prime Minister rule set (an unreviewed draft) is assessed by the real Rule
Engine. Facts are given as the extraction would leave them; situation facts are the node
state the reviewed Role Play scenario sets.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from app.ai.citation import Facts
from app.ai.graphs.scenario import (
    ExtractedFact,
    Extraction,
    ScenarioDeps,
    checked_facts,
    numeric_keys,
    run,
)
from app.domain.rules.engine import Fact, Predicate, RequiredFact, Rule, evaluate
from app.schemas.jsonb.scenario import Fact as ResultFact
from app.services.role_play_assessment import LABELS, NOTICE, Situation, assess_written
from scripts.part_v.artifact import combined_corpus
from scripts.role_play.candidates import read_candidates as read_role_play
from scripts.role_play.store import _state
from scripts.scenario.candidates import read_candidates
from tests.ai_fakes import FakeStore
from tests.unit.test_scenario_graph import CORPUS, ScriptedProvider

DOCS = Path(__file__).resolve().parents[3] / "docs" / "content-review"
PM = read_candidates(combined_corpus(), DOCS / "scenario_pm_candidates.json").scenarios[0].scenario
RP = read_role_play(combined_corpus(), DOCS / "role_play_pm_candidates.json").scenarios[0].scenario
# As production reads them: candidate -> stored node state -> Situation.
SITUATIONS = {n.key: Situation.from_state(_state(n)) for n in RP.nodes}
SOURCE = uuid.uuid4()
TODAY = date(2026, 10, 19)
QUESTIONS = {f.key: f.question for f in PM.facts}
APPOINT = "Appointing the person as a Minister"
SIZE = "Setting the size of the Council of Ministers"


def _citation(article: str, clause: str | None) -> dict[str, Any]:
    return {
        "citation_id": str(uuid.uuid4()),
        "chunk_id": f"part-v:article-{article}{clause or ''}",
        "source_id": str(SOURCE),
        "document": "The Constitution of India",
        "authority": "Fixture",
        "version": "2026-05-01",
        "article": article,
        "part": "V",
        "clause": clause,
        "page": 34,
        "media_id": None,
        "start_seconds": None,
        "effective_date": None,
    }


RULES = [
    Rule(
        r.rule_key,
        r.action,
        r.status,
        r.stored_explanation(),
        _citation(r.references[0].article_number, r.references[0].clause),
        all=tuple(Predicate(p.fact, p.op, p.value) for p in r.condition.all),
        any=tuple(Predicate(p.fact, p.op, p.value) for p in r.condition.any),
        required_facts=tuple(RequiredFact(k, PM.question(k)) for k in r.required_facts),
        priority=r.priority,
    )
    for r in PM.rules
]


def said(**facts: Any) -> list[ResultFact]:
    """Facts the learner stated in their own words (provided)."""
    return [
        ResultFact(key=k, value=v, state="provided", evidence_span="(their words)")
        for k, v in facts.items()
    ]


def assess(facts: list[ResultFact], situation: str | None = None, **kw: Any) -> Any:
    found = SITUATIONS.get(situation or "") or Situation()
    return assess_written(facts, found, RULES, QUESTIONS, TODAY, **kw)


def by_clause(result: Any) -> dict[str, str]:
    return {f"{c.clause}|{c.action}": c.result for c in result.clauses}


def test_regression_a_procedural_pass_never_hides_the_council_size_prohibition() -> None:
    """Through the President, an eligible MP, but a Council of 90 in the fictional House of 540."""
    result = assess(
        said(
            appoints_minister=True,
            appointment_through_president=True,
            appointee_member_of_parliament=True,
            appointee_disqualified_tenth_schedule=False,
            ministers_added=30,
        ),
        "size",  # the situation sets the House (540) and the current Council (60)
    )
    clauses = by_clause(result)
    assert clauses[f"Article 75(1)|{APPOINT}"] == "allowed"
    assert clauses[f"Article 75(1A)|{SIZE}"] == "not_allowed"
    assert (result.verdict, result.label) == ("not_allowed", LABELS["not_allowed"])
    assert result.score_delta == -1 and result.next_action == "choose_an_option"


def test_situation_facts_are_used_and_need_not_be_repeated() -> None:
    result = assess(
        said(appoints_minister=True, appointment_through_president=True, ministers_added=1),
        "appoint",
    )
    assert result.verdict == "conditions_required"  # a non-member (set by the situation)
    assert result.questions == []  # nothing the situation already set is asked
    assert {f.key for f in result.situation_facts} >= {"house_members", "current_ministers"}
    non_member = next(c for c in result.clauses if c.clause == "Article 75(5)")
    assert any("six consecutive months" in c for c in non_member.conditions)
    assert "taking office" in non_member.why  # appointment is not entering office


def test_a_contradicting_statement_is_reported_and_never_overwrites_the_situation() -> None:
    result = assess(
        said(appoints_minister=True, appointment_through_president=True, ministers_added=1),
        "appoint",
        conflicts=[
            "appointee_member_of_parliament: your text gave True; this situation sets False"
        ],
    )
    assert result.conflicts and result.verdict == "conditions_required"


def test_an_unresolved_applicable_check_prevents_an_unconditional_pass() -> None:
    result = assess(
        said(
            appoints_minister=True,
            appointment_through_president=True,
            appointee_member_of_parliament=True,
            appointee_disqualified_tenth_schedule=False,
        )
    )  # no situation: the Council size after the appointment is unknown
    assert result.verdict == "cannot_determine" and result.reason == "missing_facts"
    assert QUESTIONS["total_ministers_after"] in result.questions
    assert "allowed" in by_clause(result).values()  # the procedural pass is still shown
    assert result.score_delta == 0 and result.next_action == "answer_questions"


def test_same_status_rules_are_all_kept() -> None:
    result = assess(
        said(
            appoints_minister=True,
            appointment_through_president=False,
            appointee_disqualified_tenth_schedule=True,
        )
    )
    prohibited = {c.clause for c in result.clauses if c.result == "not_allowed"}
    assert prohibited == {"Article 75(1)", "Article 75(1B)"}
    alternative = next(c for c in result.clauses if c.clause == "Article 75(1)")
    assert alternative.compliant_alternative == "advise the President to make the appointment."


def test_rule_priority_is_the_engine_s_lower_number_first() -> None:
    """Verified on the engine itself: priority 50 (75(1B)) decides before 60 (75(1))."""
    facts = [
        Fact("appoints_minister", True, "provided"),
        Fact("appointment_through_president", False, "provided"),
        Fact("appointee_disqualified_tenth_schedule", True, "provided"),
    ]
    decision = next(d for d in evaluate(RULES, facts, TODAY) if d.action == APPOINT)
    assert decision.rule_id == "appoint-disqualified"


def test_a_redundant_variant_rule_does_not_block_a_size_decision() -> None:
    result = assess(said(ministers_added=21), "size")  # 60 + 21 = 81
    assert (result.verdict, result.questions) == ("allowed", [])
    assert "not a complete legal clearance" in result.summary


def test_article_78c_needs_a_minister_s_decision_the_council_has_not_considered() -> None:
    open_ = assess(said(submits_to_council=True, president_requires_council_consideration=True))
    assert open_.verdict == "cannot_determine"
    assert QUESTIONS["minister_decided_matter"] in open_.questions
    both = said(submits_to_council=True, furnishes_information=True)
    assert assess(both, "solo").verdict == "allowed"
    refused = assess(said(submits_to_council=False), "solo")
    assert refused.verdict == "not_allowed"
    submit = next(c for c in refused.clauses if c.clause == "Article 78(c)")
    assert submit.compliant_alternative == "submit the matter to the Council."


def test_the_information_request_is_part_of_the_third_situation() -> None:
    assert SITUATIONS["solo"].established["president_called_for_information"] is True
    assert assess(said(furnishes_information=False), "solo").verdict == "not_allowed"


def test_taking_office_without_the_oaths_is_not_allowed() -> None:
    result = assess(said(enters_office=True, oath_administered_by_president=False))
    assert result.verdict == "not_allowed"
    assert result.clauses[0].clause == "Article 75(4)"


def test_a_decision_outside_reviewed_coverage_concludes_nothing() -> None:
    result = assess(said(), "end")
    assert (result.verdict, result.reason, result.score_delta, result.clauses) == (
        "cannot_determine",
        "outside_coverage",
        0,
        [],
    )
    assert result.next_action == "revise_or_choose" and result.notice == NOTICE


def test_an_assumed_fact_is_listed_and_not_used() -> None:
    facts = said(appoints_minister=True) + [
        ResultFact(
            key="appointment_through_president", value=True, state="inferred", evidence_span=None
        )
    ]
    result = assess(facts, "appoint")
    assert result.verdict == "cannot_determine"
    assert result.assumptions_not_used == [
        f"{QUESTIONS['appointment_through_president']} (only assumed from your text, so not used)"
    ]


def test_minister_counts_must_be_positive_integers() -> None:
    numeric = numeric_keys(RULES)
    assert "total_ministers_after" in numeric

    def state(value: Any) -> tuple[str, Any]:
        extraction = Extraction(
            situation_summary="x",
            facts=[
                ExtractedFact(
                    key="total_ministers_after", value=value, state="provided", evidence_span="90"
                )
            ],
            issues=[],
            emergency=False,
        )
        found = checked_facts(extraction, "90", QUESTIONS, numeric)
        (f,) = [f for f in found if f.key == "total_ministers_after"]
        return f.state, f.value

    assert state(90) == ("provided", 90)
    assert state(90.0) == ("provided", 90)
    assert state(-5)[0] == "ambiguous"
    assert state(12.5)[0] == "ambiguous"
    assert state(0)[0] == "ambiguous"
    assert state(True)[0] == "ambiguous"


def test_the_graph_uses_situation_facts_and_reports_conflicts() -> None:
    extraction = Extraction(
        situation_summary="An appointment.",
        facts=[
            ExtractedFact(
                key="appoints_minister", value=True, state="provided", evidence_span="appoint Asha"
            ),
            ExtractedFact(
                key="house_members", value=600, state="provided", evidence_span="600 members"
            ),
        ],
        issues=[],
        emergency=False,
    )
    deps = ScenarioDeps(
        provider=ScriptedProvider(extraction),
        store=FakeStore({}),
        corpus=CORPUS,
        namespace="auth",
        top_k=8,
        min_score=0.5,
        budget=6000,
        verified_articles=frozenset({"75", "78"}),
        facts=Facts(frozenset({SOURCE}), frozenset({"75", "78"}), frozenset()),
        source_id=SOURCE,
        rules=RULES,
        fact_questions=QUESTIONS,
        today=TODAY,
        established=SITUATIONS["appoint"].established,
    )
    text = "I will appoint Asha. The House has 600 members."
    out = asyncio.run(run(deps, text, deadline_seconds=10))
    assert out.conflicts == ["house_members: your text gave 600; this situation sets 540"]
    assert "house_members" not in {f["key"] for f in out.result["facts"]}  # never re-extracted


# ------------------------------------------------- situation facts vs decision outcomes

APPOINT_FACTS = {"appoints_minister": True, "appointment_through_president": True}
SIZE_CLAUSE = "Article 75(1A)|Setting the size of the Council of Ministers"


def size_fact(result: Any) -> Any:
    return next((f for f in result.situation_facts if f.key == "total_ministers_after"), None)


def test_appointing_asha_alone_calculates_61_from_60_with_honest_provenance() -> None:
    result = assess(said(**APPOINT_FACTS, ministers_added=1), "appoint")
    fact = size_fact(result)
    assert fact is not None and fact.value == 61
    assert fact.statement == "Calculated: 60 (set by the situation) + 1 (from your decision) = 61."
    assert by_clause(result)[SIZE_CLAUSE] == "allowed"


def test_making_no_appointment_leaves_60() -> None:
    result = assess(said(appoints_minister=False, ministers_added=0), "appoint")
    assert size_fact(result).value == 60
    assert result.verdict == "allowed"


def test_adding_30_makes_90_and_triggers_the_limit() -> None:
    result = assess(said(**APPOINT_FACTS, ministers_added=30), "appoint")
    assert size_fact(result).value == 90
    assert result.verdict == "not_allowed"
    assert by_clause(result)[SIZE_CLAUSE] == "not_allowed"


def test_a_removal_is_outside_the_situation_and_never_evaluated_with_a_stale_size() -> None:
    result = assess(said(**APPOINT_FACTS, ministers_added=1, removes_ministers=True), "appoint")
    assert size_fact(result) is None  # no calculated size, and never 61
    assert any("Removing Ministers is outside" in o for o in result.outside_coverage)
    assert result.verdict == "cannot_determine"
    assert by_clause(result).get(SIZE_CLAUSE) != "allowed"


def test_a_count_the_decision_does_not_give_is_asked_never_assumed() -> None:
    result = assess(said(**APPOINT_FACTS), "appoint")
    assert size_fact(result) is None
    assert result.verdict == "cannot_determine"
    assert SITUATIONS["appoint"].input_questions["ministers_added"] in result.questions


def test_a_stated_total_that_contradicts_the_calculation_is_undetermined() -> None:
    facts = said(**APPOINT_FACTS, ministers_added=1, total_ministers_after=75)
    result = assess(facts, "appoint")
    assert size_fact(result) is None
    assert any("left undetermined" in c for c in result.conflicts)
    assert result.verdict == "cannot_determine"


def test_a_fractional_or_negative_count_is_never_used() -> None:
    for bad in (-3, 1.5):
        result = assess(said(**APPOINT_FACTS, ministers_added=bad), "appoint")
        assert size_fact(result) is None and result.verdict == "cannot_determine"


# ------------------------------------------------- predefined and written consistency


def test_submitting_alone_leaves_the_information_duty_unresolved() -> None:
    result = assess(said(submits_to_council=True), "solo")
    by_action = {c.action: c.result for c in result.clauses}
    assert (
        by_action[
            "Responding when the President requires a Minister's decision to go to the Council"
        ]
        == "allowed"
    )
    assert by_action["Responding to the President's request for information"] == "unresolved"
    assert result.verdict == "cannot_determine" and result.next_action == "answer_questions"
    assert QUESTIONS["furnishes_information"] in result.questions  # never inferred from silence


EQUIVALENT: dict[str, dict[str, Any]] = {  # option -> the same decision stated in writing
    "appoint-advise": {**APPOINT_FACTS, "ministers_added": 1},
    "appoint-announce": {
        "appoints_minister": True,
        "appointment_through_president": False,
        "ministers_added": 1,
    },
    "appoint-drop": {"appoints_minister": False, "ministers_added": 0},
    "size-90": {**APPOINT_FACTS, "ministers_added": 30},
    "size-81": {"ministers_added": 21},
    "solo-submit": {"submits_to_council": True},
    "solo-refuse": {"submits_to_council": False},
    "solo-information": {"submits_to_council": True, "furnishes_information": True},
}


def test_every_predefined_option_matches_its_written_equivalent() -> None:
    """Points may differ by mode, but: prohibited exactly when a clause is not allowed;
    permitted only when every applicable clause is allowed; a partial action is conditional;
    and every clause the written decision leaves open or forbids is cited by the option."""
    options = {o.key: o for o in RP.options}
    assert set(EQUIVALENT) == set(options)
    for key, facts in EQUIVALENT.items():
        option = options[key]
        written = assess(said(**facts), option.node)
        results = {c.result for c in written.clauses}
        status = option.outcome.status
        assert (status == "prohibited") == ("not_allowed" in results), key
        if status == "permitted":
            assert written.verdict == "allowed", key
        if status == "conditional":
            assert written.verdict in ("conditions_required", "cannot_determine"), key
        cited = {f"Article {r.article_number}{r.clause or ''}" for r in option.outcome.references}
        # A prohibition stands whatever else is open, so a prohibited option must cite every
        # clause that forbids it; any other option must cite every clause left open or failed.
        wanted = "not_allowed" if status == "prohibited" else None
        decisive = {
            c.clause
            for c in written.clauses
            if (c.result == wanted if wanted else c.result != "allowed")
        }
        assert decisive <= cited, (key, decisive - cited)
