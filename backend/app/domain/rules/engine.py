"""The Rule Engine — §17 (REQ-RULE-001–005), §18.3 (fact states). Pure: no I/O, no LLM.

``evaluate(rules, facts, today)`` decides, for each action the rules name, one status:
``permitted``, ``prohibited``, ``conditional`` or ``unknown``. It is the only place a
status is set (REQ-SCN-007); a model never chooses one.

Only a ``provided`` fact counts as evidence. Each predicate is:

- **holds** — the fact is ``provided`` and the predicate is true of its value;
- **fails** — the fact is ``provided`` and the predicate is false of its value;
- **unset** — anything else: the fact is ``inferred`` (assumed), ``ambiguous``, ``unknown`` or
  absent. An unset predicate neither establishes nor excludes a condition; it becomes a
  question (an inferred fact is asked to be confirmed) and a fact dependency.

A condition is ``all`` (every predicate) and, when present, ``any`` (at least one): a single
holding ``any`` branch establishes it even if the other branches are unset; it fails only when
every branch fails. Rules with ``effective_date`` after ``today`` are ignored (step 2). For one
action, established rules compete by ``priority`` (lower first), then by severity at equal
priority (prohibited > conditional > permitted, step 4). The winner's status is final only if
no rule that would outrank it with a different status is still unset, and every
``required_fact`` is ``provided``
(step 7); otherwise the action is ``conditional`` — undecided until the listed facts are
confirmed — and ``rule_status`` keeps the winner's own status. A rule whose own status is
``conditional`` (conditions or approvals needed) gives ``conditional`` when established.

An action no rule establishes is ``unknown`` (step 5) with an ``undetermined_reason``:
``missing_facts`` when some rule is still unset (its questions are asked), or
``outside_rule_set`` when provided facts rule every rule out — the reviewed rules do not
cover the case, and other provisions have not been evaluated. Every decided result carries
``rule_id``, ``explanation`` and ``citation`` (step 6). Output order is deterministic.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import IntEnum
from typing import Any, Literal

Status = Literal["permitted", "prohibited", "conditional", "unknown"]
RuleStatus = Literal["permitted", "prohibited", "conditional"]
Undetermined = Literal["missing_facts", "outside_rule_set"]
FactState = Literal["provided", "inferred", "ambiguous", "unknown"]
_SEVERITY = {"prohibited": 0, "conditional": 1, "permitted": 2}


class Truth(IntEnum):
    FAILS = 0
    UNSET = 1
    HOLDS = 2


@dataclass(frozen=True)
class Fact:
    key: str
    value: Any
    state: FactState


@dataclass(frozen=True)
class Predicate:
    fact: str
    op: Literal["eq", "in", "gte", "lte", "exists"]
    value: Any = None


@dataclass(frozen=True)
class RequiredFact:
    key: str
    question: str


@dataclass(frozen=True)
class Rule:
    rule_id: str
    action: str
    status: Literal["permitted", "prohibited", "conditional"]
    explanation: str
    citation: Any
    all: tuple[Predicate, ...] = ()
    any: tuple[Predicate, ...] = ()
    required_facts: tuple[RequiredFact, ...] = ()
    priority: int = 100
    version: str = "1"
    effective_date: date | None = None


@dataclass(frozen=True)
class Decision:
    action: str
    status: Status
    rule_id: str | None
    explanation: str | None
    citation: Any
    fact_dependencies: tuple[str, ...] = ()
    clarifying_questions: tuple[str, ...] = ()
    #: The deciding rule's own status (equal to ``status`` when that status is final).
    rule_status: RuleStatus | None = None
    #: Why an ``unknown`` action is undetermined; ``None`` for any other status.
    undetermined_reason: Undetermined | None = None


@dataclass
class _Candidate:
    rule: Rule
    truth: Truth
    unset: list[str] = field(default_factory=list)
    inferred: list[str] = field(default_factory=list)


def _compare(op: str, actual: Any, expected: Any) -> bool:
    try:
        if op == "eq":
            return bool(actual == expected)
        if op == "in":
            return actual in expected
        if op == "gte":
            return bool(actual >= expected)
        if op == "lte":
            return bool(actual <= expected)
        if op == "exists":
            return actual is not None
    except TypeError:
        return False
    return False


def _predicate(p: Predicate, facts: Mapping[str, Fact]) -> Truth:
    fact = facts.get(p.fact)
    if fact is None or fact.state != "provided":
        return Truth.UNSET
    return Truth.HOLDS if _compare(p.op, fact.value, p.value) else Truth.FAILS


def _condition(rule: Rule, facts: Mapping[str, Fact]) -> _Candidate:
    values = [(p, _predicate(p, facts)) for p in rule.all]
    all_truth = min((t for _, t in values), default=Truth.HOLDS)
    any_values = [(p, _predicate(p, facts)) for p in rule.any]
    any_truth = max((t for _, t in any_values), default=Truth.HOLDS)
    truth = min(all_truth, any_truth)
    # Only what could still change the outcome is asked: nothing for a rule already ruled
    # out, and no other ``any`` branch once one holds.
    pending = (
        [] if truth == Truth.FAILS else values + ([] if any_truth == Truth.HOLDS else any_values)
    )
    unset = sorted({p.fact for p, t in pending if t == Truth.UNSET})
    inferred = [k for k in unset if getattr(facts.get(k), "state", None) == "inferred"]
    return _Candidate(rule, truth, unset=unset, inferred=inferred)


def _questions(rules: Iterable[Rule], keys: Iterable[str]) -> list[str]:
    """The wording each rule gives a fact's question (the first rule naming it wins), else a
    generic question. Every rule for the action is consulted, not only one of them."""
    asked: dict[str, str] = {}
    for rule in rules:
        for r in rule.required_facts:
            asked.setdefault(r.key, r.question)
    return [asked.get(k, f"Can you tell me more about: {k.replace('_', ' ')}?") for k in keys]


def _rank(c: _Candidate) -> tuple[int, int, str]:
    return (c.rule.priority, _SEVERITY[c.rule.status], c.rule.rule_id)


def _decide(action: str, candidates: list[_Candidate], facts: Mapping[str, Fact]) -> Decision:
    every_rule = [c.rule for c in candidates]
    live = [c for c in candidates if c.truth == Truth.HOLDS]
    if not live:
        pending = [c for c in candidates if c.truth == Truth.UNSET]
        keys = sorted({k for c in pending for k in c.unset})
        return Decision(
            action,
            "unknown",
            None,
            None,
            None,
            tuple(keys),
            tuple(dict.fromkeys(_questions(every_rule, keys))),
            undetermined_reason="missing_facts" if pending else "outside_rule_set",
        )
    winner = min(live, key=_rank)
    rule = winner.rule
    # An unset rule that would outrank the winner may still apply: the winner is not final.
    blocking = sorted(
        {
            k
            for c in candidates
            if c.truth == Truth.UNSET
            and _rank(c) < _rank(winner)
            and c.rule.status != rule.status  # the same status could not change the answer
            for k in c.unset
        }
    )
    missing = [
        r.key for r in rule.required_facts if getattr(facts.get(r.key), "state", None) != "provided"
    ]
    if not blocking and not missing:
        return Decision(
            action,
            rule.status,
            rule.rule_id,
            rule.explanation,
            rule.citation,
            rule_status=rule.status,
        )
    dependencies = sorted(set(blocking) | set(missing))
    return Decision(
        action,
        "conditional",
        rule.rule_id,
        rule.explanation,
        rule.citation,
        tuple(dependencies),
        tuple(dict.fromkeys(_questions([rule, *every_rule], dependencies))),
        rule_status=rule.status,
    )


def evaluate(rules: Sequence[Rule], facts: Iterable[Fact], today: date) -> list[Decision]:
    """One decision per action, ordered by action (REQ-RULE-002, REQ-RULE-004)."""
    known = {f.key: f for f in facts}
    by_action: dict[str, list[_Candidate]] = {}
    for rule in sorted(rules, key=lambda r: r.rule_id):
        if rule.effective_date is not None and rule.effective_date > today:
            continue
        by_action.setdefault(rule.action, []).append(_condition(rule, known))
    return [_decide(action, by_action[action], known) for action in sorted(by_action)]


@dataclass(frozen=True)
class RuleCheck:
    """One rule's evaluation on the facts: ``holds`` (established by provided facts),
    ``fails`` (ruled out by a provided fact) or ``unset`` (undecided), with the facts still
    needed. Used to report every clause, not only each action's deciding rule."""

    rule: Rule
    truth: Literal["holds", "fails", "unset"]
    unset: tuple[str, ...]
    questions: tuple[str, ...]


def check_rules(rules: Sequence[Rule], facts: Iterable[Fact], today: date) -> list[RuleCheck]:
    """Every rule in effect, checked on its own, in a deterministic order (action, rule id)."""
    known = {f.key: f for f in facts}
    by_action: dict[str, list[Rule]] = {}
    for rule in rules:
        if rule.effective_date is None or rule.effective_date <= today:
            by_action.setdefault(rule.action, []).append(rule)
    checks: list[RuleCheck] = []
    for action in sorted(by_action):
        siblings = by_action[action]
        for rule in sorted(siblings, key=lambda r: r.rule_id):
            candidate = _condition(rule, known)
            truth: Literal["holds", "fails", "unset"] = (
                "holds"
                if candidate.truth == Truth.HOLDS
                else "fails"
                if candidate.truth == Truth.FAILS
                else "unset"
            )
            unset = tuple(candidate.unset) if truth == "unset" else ()
            checks.append(
                RuleCheck(rule, truth, unset, tuple(_questions([rule, *siblings], unset)))
            )
    return checks
