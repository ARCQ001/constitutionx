"""The Rule Engine — §17 (REQ-RULE-002 steps 1–7, REQ-RULE-004), §18.3 fact states. Pure."""

from __future__ import annotations

import random
from datetime import date

import pytest

from app.domain.rules.engine import Fact, Predicate, RequiredFact, Rule, evaluate

TODAY = date(2026, 10, 17)
ARRESTED = Predicate("arrested", "eq", True)
OVER_24H = Predicate("hours_in_custody", "gte", 24)
NO_MAGISTRATE = Predicate("magistrate_authorised", "eq", False)

PRODUCE = Rule(
    "r-produce",
    "Ask to be produced before a magistrate",
    "permitted",
    "Article 22(2) requires production within 24 hours.",
    {"article": "22"},
    all=(ARRESTED,),
    required_facts=(RequiredFact("arrested", "Were you arrested?"),),
)
DETAIN = Rule(
    "r-detain",
    "Continued custody without a magistrate",
    "prohibited",
    "Article 22(2): no detention beyond 24 hours without a magistrate's authority.",
    {"article": "22"},
    all=(ARRESTED, OVER_24H, NO_MAGISTRATE),
    required_facts=(
        RequiredFact("hours_in_custody", "How many hours have you been held?"),
        RequiredFact("magistrate_authorised", "Has a magistrate authorised the custody?"),
    ),
)


def facts(**states: tuple[object, str]) -> list[Fact]:
    return [Fact(k, v, s) for k, (v, s) in states.items()]  # type: ignore[arg-type]


def by_action(
    rules: list[Rule], given: list[Fact]
) -> dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return {
        d.action: (d.status, d.fact_dependencies, d.clarifying_questions)
        for d in evaluate(rules, given, TODAY)
    }


def test_provided_facts_decide_with_the_rules_status_and_citation() -> None:
    given = facts(
        arrested=(True, "provided"),
        hours_in_custody=(30, "provided"),
        magistrate_authorised=(False, "provided"),
    )
    decisions = evaluate([PRODUCE, DETAIN], given, TODAY)
    assert [(d.action, d.status, d.rule_id) for d in decisions] == [
        ("Ask to be produced before a magistrate", "permitted", "r-produce"),
        ("Continued custody without a magistrate", "prohibited", "r-detain"),
    ]
    assert all(d.citation == {"article": "22"} and d.explanation for d in decisions)


def test_an_inferred_fact_never_satisfies_a_condition_and_is_asked_to_be_confirmed() -> None:
    given = facts(
        arrested=(True, "provided"),
        hours_in_custody=(30, "inferred"),
        magistrate_authorised=(False, "provided"),
    )
    status, dependencies, questions = by_action([DETAIN], given)[
        "Continued custody without a magistrate"
    ]
    assert status == "unknown"
    assert dependencies == ("hours_in_custody",)
    assert questions == ("How many hours have you been held?",)


def test_an_inferred_fact_never_excludes_a_condition() -> None:
    given = facts(arrested=(True, "provided"), hours_in_custody=(3, "inferred"))
    (decision,) = evaluate([DETAIN], given, TODAY)
    assert decision.status == "unknown" and decision.undetermined_reason == "missing_facts"


def test_unknown_facts_give_unknown_with_clarifying_questions_never_permitted() -> None:
    given = facts(arrested=(True, "provided"))
    status, _, questions = by_action([DETAIN], given)["Continued custody without a magistrate"]
    assert status == "unknown"
    assert "How many hours have you been held?" in questions


def test_an_ambiguous_fact_is_not_satisfied_and_is_asked_about() -> None:
    given = facts(arrested=(True, "ambiguous"))
    status, _, questions = by_action([PRODUCE], given)["Ask to be produced before a magistrate"]
    assert status == "unknown" and questions == ("Were you arrested?",)


def test_a_false_fact_means_the_rule_does_not_apply() -> None:
    given = facts(arrested=(False, "provided"))
    assert by_action([PRODUCE], given)["Ask to be produced before a magistrate"][0] == "unknown"


def test_lower_priority_number_wins_and_prohibited_beats_permitted_at_equal_priority() -> None:
    allow = Rule("a", "Act", "permitted", "x", None, all=(ARRESTED,), priority=50)
    forbid = Rule("b", "Act", "prohibited", "y", None, all=(ARRESTED,), priority=50)
    late = Rule("c", "Act", "permitted", "z", None, all=(ARRESTED,), priority=10)
    given = facts(arrested=(True, "provided"))
    assert evaluate([allow, forbid], given, TODAY)[0].status == "prohibited"
    assert evaluate([allow, forbid, late], given, TODAY)[0].rule_id == "c"


def test_a_rule_not_yet_in_effect_is_ignored() -> None:
    future = Rule(
        "f", "Act", "permitted", "x", None, all=(ARRESTED,), effective_date=date(2027, 1, 1)
    )
    assert evaluate([future], facts(arrested=(True, "provided")), TODAY) == []


def test_a_missing_required_fact_degrades_a_held_rule_to_conditional() -> None:
    rule = Rule(
        "r",
        "Act",
        "permitted",
        "x",
        None,
        all=(ARRESTED,),
        required_facts=(RequiredFact("place", "Where?"),),
    )
    status, dependencies, _ = by_action([rule], facts(arrested=(True, "provided")))["Act"]
    assert status == "conditional" and dependencies == ("place",)


@pytest.mark.parametrize("seed", range(25))
def test_the_same_input_in_any_order_gives_the_same_output(seed: int) -> None:
    """REQ-RULE-004 (property): order of rules and facts never changes the result."""
    rng = random.Random(seed)  # noqa: S311 — reproducible shuffles, not security
    rules = [PRODUCE, DETAIN] + [
        Rule(
            f"x{i}",
            rng.choice(["A", "B"]),
            rng.choice(["permitted", "prohibited", "conditional"]),
            "e",
            None,
            all=(Predicate("n", rng.choice(["gte", "lte", "eq"]), rng.randint(0, 5)),),
            priority=rng.randint(1, 3),
        )
        for i in range(8)
    ]
    given = facts(
        arrested=(True, rng.choice(["provided", "inferred", "unknown"])),
        n=(rng.randint(0, 5), "provided"),
    )
    expected = evaluate(rules, given, TODAY)
    for _ in range(5):
        rng.shuffle(rules)
        rng.shuffle(given)
        assert evaluate(rules, given, TODAY) == expected


def test_unknown_uses_the_question_wording_of_any_rule_for_the_action() -> None:
    """An unknown action asks each missing fact in the wording a rule gives it, even when the
    first rule for that action (by id) does not name the fact."""
    rules = [
        Rule(
            "a-exception",
            "hold",
            "conditional",
            "Exception.",
            None,
            all=(Predicate("arrested", "eq", True),),
            any=(Predicate("alien", "eq", True),),
            required_facts=(RequiredFact("arrested", "Was the person arrested?"),),
        ),
        Rule(
            "b-main",
            "hold",
            "prohibited",
            "Main rule.",
            None,
            all=(Predicate("arrested", "eq", True), Predicate("alien", "eq", False)),
            required_facts=(
                RequiredFact("arrested", "Was the person arrested?"),
                RequiredFact("alien", "Is the person an enemy alien?"),
            ),
        ),
    ]
    [decision] = evaluate(rules, [Fact("arrested", True, "provided")], date(2026, 10, 19))
    assert decision.status == "unknown"
    assert decision.clarifying_questions == ("Is the person an enemy alien?",)
