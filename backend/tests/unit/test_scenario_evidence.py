"""Evidence requirements for Scenario facts and Article 22(3) exceptions — §17, §18.3.

The committed draft rules (``scenario_candidates.json``, revision 2) are run through the real
Rule Engine. Article 22(3) has no rule of its own there: when it may apply, the protecting
rules cannot hold, and the result is ``unknown`` — never permission. An exception-style rule
(as revision 1 drafted) is also exercised: the OR logic, and the regression in which an
assumed fact activated it.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.graphs.scenario import ExtractedFact, Extraction, checked_facts
from app.domain.rules.engine import Fact, Predicate, RequiredFact, Rule, evaluate
from scripts.part_iii.artifact import read_artifact
from scripts.scenario.candidates import read_candidates

TODAY = date(2026, 10, 19)
SCENARIO = read_candidates(read_artifact()).by_key()["scn-arrest-article-22"].scenario
RULES = [
    Rule(
        r.rule_key,
        r.action,
        r.status,
        r.explanation,
        {"article": r.references[0].article_number, "clause": r.references[0].clause},
        all=tuple(Predicate(p.fact, p.op, p.value) for p in r.condition.all),
        any=tuple(Predicate(p.fact, p.op, p.value) for p in r.condition.any),
        required_facts=tuple(RequiredFact(k, SCENARIO.question(k)) for k in r.required_facts),
        priority=r.priority,
    )
    for r in SCENARIO.rules
]
GROUNDS = "Keeping the arrested person in custody without telling them the grounds of arrest"
ALIEN_Q = SCENARIO.question("enemy_alien")
NOT_PREVENTIVE = ("preventive_detention", False, "provided")


def run(*given: tuple[str, object, str]) -> dict[str, tuple[str, str | None, tuple[str, ...]]]:
    facts = [Fact(k, v, s) for k, v, s in given]  # type: ignore[arg-type]
    return {
        d.action: (d.status, d.rule_id, d.clarifying_questions)
        for d in evaluate(RULES, facts, TODAY)
    }


# ------------------------------------------------------------------ the committed rules


def test_all_facts_provided_outside_22_3_give_prohibited() -> None:
    out = run(
        ("arrested", True, "provided"),
        ("enemy_alien", False, "provided"),
        NOT_PREVENTIVE,
        ("custody_over_24h", True, "provided"),
        ("magistrate_authorised", False, "provided"),
    )
    assert {status for status, _, _ in out.values()} == {"prohibited"}


@pytest.mark.parametrize(
    "exception",
    [
        ("enemy_alien", True, "provided"),
        ("preventive_detention", True, "provided"),
    ],
)
def test_a_provided_22_3_exception_gives_unknown_never_a_status_even_if_the_other_is_unknown(
    exception: tuple[str, object, str],
) -> None:
    out = run(("arrested", True, "provided"), exception)  # the other exception fact: unknown
    assert {(status, rule) for status, rule, _ in out.values()} == {("unknown", None)}


@pytest.mark.parametrize("state", ["inferred", "ambiguous", "unknown"])
def test_an_unproven_exception_cannot_decide_and_its_question_is_asked(state: str) -> None:
    value = None if state == "unknown" else True
    out = run(("arrested", True, "provided"), ("enemy_alien", value, state), NOT_PREVENTIVE)
    status, rule, questions = out[GROUNDS]
    assert status == "unknown" and rule is None
    assert ALIEN_Q in questions


def test_an_inferred_absence_of_the_exception_never_decides_and_is_asked() -> None:
    out = run(("arrested", True, "provided"), ("enemy_alien", False, "inferred"), NOT_PREVENTIVE)
    status, rule, questions = out[GROUNDS]
    assert (status, rule) == ("unknown", None)
    assert questions == (ALIEN_Q,)


def test_no_committed_rule_can_produce_permitted() -> None:
    assert {r.status for r in RULES} == {"prohibited"}


# ------------------------------------------------------------------ an exception-style rule

EXCEPTION = Rule(
    "grounds-exception",
    GROUNDS,
    "conditional",
    "Article 22(3): clauses (1) and (2) do not apply.",
    {"article": "22", "clause": "(3)"},
    all=(Predicate("arrested", "eq", True),),
    any=(Predicate("enemy_alien", "eq", True), Predicate("preventive_detention", "eq", True)),
    required_facts=(RequiredFact("arrested", "Was the person arrested?"),),
    priority=50,
)


def exception_rule(*given: tuple[str, object, str]) -> tuple[str, str | None]:
    facts = [Fact(k, v, s) for k, v, s in given]  # type: ignore[arg-type]
    decision = evaluate([*RULES, EXCEPTION], facts, TODAY)
    found = next(d for d in decision if d.action == GROUNDS)
    return found.status, found.rule_id


def test_or_logic_one_provided_exception_holds_with_the_other_unknown() -> None:
    assert exception_rule(("arrested", True, "provided"), ("enemy_alien", True, "provided")) == (
        "conditional",
        "grounds-exception",
    )
    assert exception_rule(
        ("arrested", True, "provided"), ("preventive_detention", True, "provided")
    ) == ("conditional", "grounds-exception")


@pytest.mark.parametrize("state", ["ambiguous", "unknown"])
def test_an_ambiguous_or_unknown_exception_does_not_activate_an_exception_rule(state: str) -> None:
    value = None if state == "unknown" else True
    status, rule = exception_rule(("arrested", True, "provided"), ("enemy_alien", value, state))
    assert (status, rule) == ("unknown", None)


def test_an_inferred_exception_does_not_activate_an_exception_rule() -> None:
    """Regression: an exception-style rule used to win on an assumed fact."""
    status, rule = exception_rule(("arrested", True, "provided"), ("enemy_alien", True, "inferred"))
    assert (status, rule) == ("unknown", None)


def test_an_inferred_exception_does_not_establish_the_or_even_with_a_failing_branch() -> None:
    status, rule = exception_rule(
        ("arrested", True, "provided"),
        ("enemy_alien", True, "inferred"),
        ("preventive_detention", False, "provided"),
    )
    assert (status, rule) == ("unknown", None)


def test_both_exceptions_provided_false_rule_the_exception_out() -> None:
    status, rule = exception_rule(
        ("arrested", True, "provided"),
        ("enemy_alien", False, "provided"),
        ("preventive_detention", False, "provided"),
    )
    assert (status, rule) == ("prohibited", "grounds-prohibited")


def test_a_provided_exception_establishes_the_or_whatever_the_other_branch() -> None:
    for other in (
        ("preventive_detention", False, "provided"),
        ("preventive_detention", None, "ambiguous"),
    ):
        status, rule = exception_rule(
            ("arrested", True, "provided"), ("enemy_alien", True, "provided"), other
        )
        assert (status, rule) == ("conditional", "grounds-exception")


def test_contradictory_reports_of_an_exception_cannot_decide() -> None:
    """The model reports the same exception both ways: ambiguous, so it is asked, not used."""
    reported = Extraction(
        situation_summary="x",
        facts=[
            ExtractedFact(
                key="arrested", value=True, state="provided", evidence_span="was arrested"
            ),
            ExtractedFact(key="enemy_alien", value=True, state="provided", evidence_span="Monday"),
            ExtractedFact(key="enemy_alien", value=False, state="provided", evidence_span="Monday"),
        ],
        issues=[],
        emergency=False,
    )
    facts = checked_facts(reported, TEXT, VOCABULARY)
    assert next(f for f in facts if f.key == "enemy_alien").state == "ambiguous"
    decision = next(d for d in evaluate([*RULES, EXCEPTION], facts, TODAY) if d.action == GROUNDS)
    assert (decision.status, decision.rule_id) == ("unknown", None)
    assert decision.undetermined_reason == "missing_facts"


def test_an_unset_higher_priority_rule_keeps_a_lower_one_from_being_final() -> None:
    """An unknown fact must not exclude a condition: the exception might still apply."""
    lower = Rule(
        "grounds-lower",
        GROUNDS,
        "prohibited",
        "x",
        None,
        all=(Predicate("arrested", "eq", True),),
        priority=200,
    )
    facts = [Fact("arrested", True, "provided")]
    decision = next(d for d in evaluate([EXCEPTION, lower], facts, TODAY) if d.action == GROUNDS)
    assert (decision.status, decision.rule_status, decision.rule_id) == (
        "conditional",
        "prohibited",
        "grounds-lower",
    )
    assert set(decision.fact_dependencies) == {"enemy_alien", "preventive_detention"}


def test_provided_facts_outside_every_rule_are_outside_the_rule_set() -> None:
    out = evaluate(RULES, [Fact("arrested", False, "provided")], TODAY)
    assert {(d.status, d.undetermined_reason, d.clarifying_questions) for d in out} == {
        ("unknown", "outside_rule_set", ())
    }


def test_a_provided_22_3_exception_is_outside_the_rule_set() -> None:
    facts = [Fact("arrested", True, "provided"), Fact("enemy_alien", True, "provided")]
    assert {d.undetermined_reason for d in evaluate(RULES, facts, TODAY)} == {"outside_rule_set"}


# ------------------------------------------------------------------ extraction evidence

TEXT = "My brother was arrested on Monday. He is not a foreign national at war with India."
VOCABULARY = {f.key: f.question for f in SCENARIO.facts}


def extract(*facts: ExtractedFact) -> dict[str, str]:
    out = Extraction(situation_summary="x", facts=list(facts), issues=[], emergency=False)
    return {f.key: f.state for f in checked_facts(out, TEXT, VOCABULARY)}


def test_provided_needs_a_quote_found_in_the_users_text() -> None:
    states = extract(
        ExtractedFact(key="arrested", value=True, state="provided", evidence_span="was arrested"),
        ExtractedFact(key="preventive_detention", value=False, state="provided"),
        ExtractedFact(
            key="magistrate_authorised",
            value=False,
            state="provided",
            evidence_span="no magistrate has seen him",
        ),
    )
    assert states["arrested"] == "provided"
    assert states["preventive_detention"] == "inferred"  # no evidence at all
    assert states["magistrate_authorised"] == "inferred"  # quote not in the text
    assert states["custody_over_24h"] == "unknown"  # never mentioned


def test_a_key_reported_twice_with_different_values_is_ambiguous() -> None:
    states = extract(
        ExtractedFact(key="arrested", value=True, state="provided", evidence_span="was arrested"),
        ExtractedFact(key="arrested", value=False, state="provided", evidence_span="Monday"),
    )
    assert states["arrested"] == "ambiguous"


def test_an_unset_outranking_rule_with_the_same_status_does_not_block() -> None:
    """It could not change the answer, so no question is asked for it."""
    higher = Rule(
        "grounds-higher",
        GROUNDS,
        "prohibited",
        "x",
        None,
        all=(Predicate("arrested", "eq", True), Predicate("enemy_alien", "eq", False)),
        priority=10,
    )
    lower = Rule(
        "grounds-lower",
        GROUNDS,
        "prohibited",
        "y",
        None,
        all=(Predicate("arrested", "eq", True),),
        priority=200,
    )
    decision = next(
        d
        for d in evaluate([higher, lower], [Fact("arrested", True, "provided")], TODAY)
        if d.action == GROUNDS
    )
    assert (decision.status, decision.rule_id, decision.clarifying_questions) == (
        "prohibited",
        "grounds-lower",
        (),
    )
