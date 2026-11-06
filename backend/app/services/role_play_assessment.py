"""Assessing a decision a learner writes in Role Play — ADR 0018; §19 with §17/§18.

``assess_written`` (pure) turns one Scenario Engine run into a ``WrittenAssessment``:

- **facts**: the learner's facts count only when provided with their own words; the
  situation's reviewed facts (node state) are added as given and never overwritten; a
  contradicting statement is reported in ``conflicts``; assumed facts are listed as not used;
- **per clause**: every rule of every action the decision touches is checked by the Rule
  Engine (``check_rules``). A rule that holds is reported with its own status, reasons,
  conditions and citation; rules with the same status are all kept. An undecided rule is
  ``unresolved`` with its questions, unless a rule of the same action, status, clause and
  conditions already holds (it could change nothing). A rule ruled out does not apply;
- **overall**: an applicable prohibition → not allowed; else an unresolved check →
  cannot determine (missing facts); else conditions → conditions required; else allowed,
  worded as "no prohibition found in the evaluated clauses", never a legal clearance;
  nothing applicable → cannot determine (outside coverage);
- **score**: allowed +2, conditions +1, not allowed −1, cannot determine 0. Clarification
  and coverage gaps are never scored. The scenario never advances; ``next_action`` says
  what to do next.

Situation facts are of three kinds, each with its own provenance: **set by the situation**
(immutable background, e.g. the fictional House of 540 and the current Council of 60);
**from your decision** (the learner's own words); and **calculated** (a decision-dependent
outcome the situation derives, e.g. 60 + the Ministers the decision adds). A calculated
outcome is never labelled as the learner's words; one the situation cannot support (a
removal, a conflicting statement, a missing input) is undetermined, never assumed.

``linked_scenario`` finds the reviewed rule set for a Role Play scenario.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentRelation
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from app.db.models.scenario import Scenario
from app.domain.rules.engine import Fact, Rule, RuleCheck, check_rules
from app.schemas.jsonb.citation import Citation
from app.schemas.jsonb.scenario import Fact as ResultFact
from app.schemas.role_play import (
    ClauseAssessment,
    ClauseResult,
    NextAction,
    SituationFact,
    Verdict,
    WrittenAssessment,
)

LABELS: dict[Verdict, str] = {
    "allowed": "Allowed under the evaluated rules",
    "not_allowed": "Not allowed under the evaluated rules",
    "conditions_required": "Conditions or approvals required",
    "cannot_determine": "Cannot determine from available facts or verified coverage",
}
SCORES: dict[Verdict, int] = {
    "allowed": 2,
    "conditions_required": 1,
    "not_allowed": -1,
    "cannot_determine": 0,
}
NOTICE = (
    "Educational consequence under the evaluated rules only. It is not a prediction of what "
    "would happen in the real world and not a complete legal verdict: other provisions, laws "
    "and rules have not been evaluated."
)
_SUMMARY: dict[tuple[str, str | None], str] = {
    ("not_allowed", None): (
        "At least one evaluated clause does not allow this decision; every clause is shown below."
    ),
    ("cannot_determine", "missing_facts"): (
        "Not every applicable check could be decided. Answer the questions to complete the "
        "assessment; nothing was assumed."
    ),
    ("conditions_required", None): (
        "The evaluated clauses allow this only with the conditions or approvals listed."
    ),
    ("allowed", None): (
        "No prohibition was found in the evaluated clauses. This is not a complete legal "
        "clearance: other provisions, laws and rules were not evaluated."
    ),
    ("cannot_determine", "outside_coverage"): (
        "This decision falls outside the reviewed rules for this situation, so nothing is "
        "concluded about it."
    ),
}
_NEXT: dict[str, str] = {
    "answer_questions": (
        "Write your decision again with the missing facts, or choose one of the options to "
        "continue. Nothing was scored."
    ),
    "choose_an_option": (
        "This assessment is recorded in your history. The situation continues when you choose "
        "one of the options."
    ),
    "revise_or_choose": (
        "Try a decision about this situation, or choose one of the options to continue. "
        "Nothing was scored."
    ),
}
_RESULT: dict[str, ClauseResult] = {
    "permitted": "allowed",
    "prohibited": "not_allowed",
    "conditional": "conditions_required",
}
_CONDITIONS = re.compile(r"Conditions or approvals needed:\s*(.+?)\.?\s*$", re.S)
_ALTERNATIVE = re.compile(r"Compliant alternative:\s*([^.]+\.)")


@dataclass(frozen=True)
class Derivation:
    key: str
    sum_of: tuple[str, ...]
    inputs: dict[str, str]  # input key -> its question
    unless: tuple[str, ...] = ()
    unless_reason: str | None = None


@dataclass(frozen=True)
class Situation:
    """What a Role Play node sets for written decisions (its reviewed state)."""

    established: dict[str, Any] = field(default_factory=dict)
    derivations: tuple[Derivation, ...] = ()
    duties: tuple[str, ...] = ()

    @property
    def input_questions(self) -> dict[str, str]:
        return {k: q for d in self.derivations for k, q in d.inputs.items()}

    @classmethod
    def from_state(cls, state: Any) -> Situation:
        if state is None:
            return cls()
        derivations: list[Derivation] = []
        duties: list[str] = []
        for flag in state.flags:
            if flag.startswith("derive:"):
                raw = json.loads(flag.removeprefix("derive:"))
                derivations.append(
                    Derivation(
                        key=raw["key"],
                        sum_of=tuple(raw["sum_of"]),
                        inputs={i["key"]: i["question"] for i in raw.get("inputs", [])},
                        unless=tuple(raw.get("unless", [])),
                        unless_reason=raw.get("unless_reason"),
                    )
                )
            elif flag.startswith("duty:"):
                duties.append(flag.removeprefix("duty:"))
        return cls(dict(state.variables), tuple(derivations), tuple(duties))


def _whole(value: object) -> int | None:
    """A non-negative whole number, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) and value >= 0 else None


@dataclass
class _Derived:
    facts: list[Fact] = field(default_factory=list)
    statements: list[str] = field(default_factory=list)
    keys: set[str] = field(default_factory=set)  # outcomes the decision touched
    outside: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)


def _summed(
    d: Derivation, situation: Situation, given: Mapping[str, ResultFact], out: _Derived
) -> tuple[int, str] | None:
    """The sum and its working, or None when an input is missing or not a whole number."""
    parts: list[str] = []
    total = 0
    for k in d.sum_of:
        if k in situation.established:
            raw, origin = situation.established[k], "set by the situation"
        elif k in given:
            raw, origin = given[k].value, "from your decision"
        else:
            if k in d.inputs:
                out.questions.append(d.inputs[k])
            return None
        value = _whole(raw)
        if value is None:
            return None
        parts.append(f"{raw} ({origin})")
        total += value
    return total, " + ".join(parts)


def _derive(learner: Mapping[str, ResultFact], situation: Situation) -> _Derived:
    out = _Derived()
    given = {k: f for k, f in learner.items() if f.state == "provided"}
    for d in situation.derivations:
        if not any(k in learner and learner[k].state != "unknown" for k in (*d.inputs, d.key)):
            continue
        out.keys.add(d.key)
        if any(k in given and given[k].value is True for k in d.unless):
            out.facts.append(Fact(d.key, None, "ambiguous"))
            out.outside.append(d.unless_reason or f"{d.key}: outside what this situation supports.")
            continue
        summed = _summed(d, situation, given, out)
        direct = given.get(d.key)
        if summed is None:
            if direct is None:
                out.facts.append(Fact(d.key, None, "unknown"))
            continue
        total, working = summed
        if direct is not None and _whole(direct.value) != total:
            out.facts.append(Fact(d.key, None, "ambiguous"))
            out.conflicts.append(
                f"{d.key}: your text gave {direct.value}, but the situation and your decision "
                f"give {total}; it is left undetermined"
            )
            continue
        out.facts.append(Fact(d.key, total, "provided"))
        out.statements.append(f"Calculated: {working} = {total}.")
    return out


def _overall(results: set[str], outside_scope: bool) -> tuple[Verdict, str | None]:
    """A prohibition first; then any open check; then conditions; then allowed. A part of the
    decision outside the situation's support prevents an unconditional result."""
    if "not_allowed" in results:
        return "not_allowed", None
    if "unresolved" in results:
        return "cannot_determine", "missing_facts"
    if outside_scope or not results:
        return "cannot_determine", "outside_coverage"
    if "conditions_required" in results:
        return "conditions_required", None
    return "allowed", None


def _clause(rule: Rule) -> str:
    c = rule.citation or {}
    return f"Article {c.get('article', '?')}{c.get('clause') or ''}"


def _why(rule: Rule) -> str:
    text = rule.explanation.removeprefix("Paraphrase: ")
    return text.split(" Conditions or approvals needed:")[0].strip()


def _conditions(rule: Rule) -> list[str]:
    found = _CONDITIONS.search(rule.explanation)
    return [c.strip() for c in found.group(1).split(";")] if found else []


def _alternative(rule: Rule) -> str | None:
    found = _ALTERNATIVE.search(rule.explanation)
    return found.group(1).strip() if found else None


def _citations(rule: Rule) -> list[Citation]:
    # Rule citations are held in JSON form (``to_rule``), so they are read as JSON.
    return [Citation.model_validate(rule.citation, strict=False)] if rule.citation else []


def _redundant(check: RuleCheck, holding: Sequence[RuleCheck]) -> bool:
    """An undecided rule that a holding rule of the same action, status, clause and
    conditions already covers: deciding it could change nothing."""
    return any(
        h.rule.action == check.rule.action
        and h.rule.status == check.rule.status
        and _clause(h.rule) == _clause(check.rule)
        and _conditions(h.rule) == _conditions(check.rule)
        for h in holding
    )


def _learned(result: ClauseResult, clause: str, why: str) -> str:
    if result == "allowed":
        return f"{clause}: no prohibition found in this clause for what you decided. {why}"
    if result == "not_allowed":
        return f"{clause}: outside the role's powers as decided. {why}"
    return f"{clause}: the role acts here only through the conditions or approvals listed. {why}"


def _say(value: object) -> str:
    if value is True:
        return "Yes."
    if value is False:
        return "No."
    return f"{value}."


def assess_written(
    facts: Sequence[ResultFact],
    established: Mapping[str, Any] | Situation,
    rules: Sequence[Rule],
    questions_for: Mapping[str, str],
    today: date,
    conflicts: Sequence[str] = (),
    model_explanation: str | None = None,
) -> WrittenAssessment:
    """The assessment of one written decision (pure)."""
    situation = established if isinstance(established, Situation) else Situation(dict(established))
    fixed = situation.established
    questions_for = {**situation.input_questions, **questions_for}
    by_key = {f.key: f for f in facts if f.key not in fixed}
    derived = _derive(by_key, situation)
    derived_keys = {f.key for f in derived.facts}
    learner = [f for f in by_key.values() if f.key not in derived_keys]
    engine = (
        [Fact(f.key, f.value, f.state) for f in learner]
        + derived.facts
        + [Fact(k, v, "provided") for k, v in sorted(fixed.items())]
    )
    mentioned = {f.key for f in learner if f.state != "unknown"} | derived.keys
    uses: dict[str, set[str]] = {}
    for rule in rules:
        uses.setdefault(rule.action, set()).update(p.fact for p in (*rule.all, *rule.any))
    relevant = {action for action, keys in uses.items() if keys & mentioned}
    relevant |= {a for a in situation.duties if a in uses}  # always applicable here
    # A calculated outcome an applicable rule needs, with no input stated: ask for the input
    # (e.g. how many people are appointed), never for the result the situation calculates.
    needed = set().union(*(uses[a] for a in relevant)) if relevant else set()
    calculated = {d.key: d for d in situation.derivations}
    asked_instead: set[str] = set()
    for key, d in calculated.items():
        if key in needed and key not in derived.keys:
            engine.append(Fact(key, None, "unknown"))
            derived.questions += [
                q for k, q in d.inputs.items() if k in d.sum_of and k not in fixed
            ]
            asked_instead.add(questions_for.get(key, key))
    checks = [c for c in check_rules(rules, engine, today) if c.rule.action in relevant]

    clauses: list[ClauseAssessment] = []
    outside: list[str] = list(derived.outside)
    learned: list[str] = []
    for action in sorted(relevant):
        own = [c for c in checks if c.rule.action == action]
        holding = [c for c in own if c.truth == "holds"]
        open_ = [c for c in own if c.truth == "unset" and not _redundant(c, holding)]
        if not holding and not open_:
            outside.append(f"{action}: the evaluated clauses do not address these facts.")
            continue
        for c in holding:
            result = _RESULT[c.rule.status]
            why = _why(c.rule)
            clauses.append(
                ClauseAssessment(
                    clause=_clause(c.rule),
                    action=action,
                    result=result,
                    why=why,
                    conditions=_conditions(c.rule),
                    compliant_alternative=_alternative(c.rule),
                    questions=[],
                    citations=_citations(c.rule),
                )
            )
            learned.append(_learned(result, _clause(c.rule), why))
        for c in open_:
            clauses.append(
                ClauseAssessment(
                    clause=_clause(c.rule),
                    action=action,
                    result="unresolved",
                    why=_why(c.rule),
                    conditions=[],
                    compliant_alternative=None,
                    questions=list(c.questions),
                    citations=_citations(c.rule),
                )
            )
    # Two rules with the same clause, action, result and reasons are one line to the learner.
    clauses = list({(c.clause, c.action, c.result, c.why): c for c in clauses}.values())
    verdict, reason = _overall({c.result for c in clauses}, bool(derived.outside))
    next_action: NextAction = (
        "answer_questions"
        if reason == "missing_facts"
        else "revise_or_choose"
        if reason == "outside_coverage"
        else "choose_an_option"
    )
    return WrittenAssessment(
        verdict=verdict,
        label=LABELS[verdict],
        reason=reason,  # type: ignore[arg-type]
        summary=_SUMMARY[(verdict, reason)],
        clauses=clauses,
        outside_coverage=outside,
        situation_facts=[
            SituationFact(
                key=k,
                value=v,
                statement=f"Set by the situation: {questions_for.get(k, k)} {_say(v)}",
            )
            for k, v in sorted(fixed.items())
        ]
        + [
            SituationFact(key=f.key, value=f.value, statement=text)
            for f, text in zip(
                [f for f in derived.facts if f.state == "provided"], derived.statements, strict=True
            )
        ],
        conflicts=list(conflicts) + derived.conflicts,
        assumptions_not_used=[
            f"{questions_for.get(f.key, f.key)} (only assumed from your text, so not used)"
            for f in learner
            if f.state == "inferred"
        ],
        questions=list(
            dict.fromkeys(
                [
                    *derived.questions,
                    *(q for c in clauses for q in c.questions if q not in asked_instead),
                ]
            )
        ),
        model_explanation=model_explanation,
        learned=list(dict.fromkeys(learned)),
        score_delta=SCORES[verdict],
        next_action=next_action,
        next_action_text=_NEXT[next_action],
        notice=NOTICE,
    )


async def linked_scenario(
    session: AsyncSession, role_play_scenario_id: uuid.UUID
) -> Scenario | None:
    """The verified Scenario Engine scenario linked to assess this Role Play scenario."""
    statement = (
        select(Scenario)
        .join(ContentRelation, ContentRelation.from_id == Scenario.id)
        .where(
            ContentRelation.from_type == ContentType.SCENARIO,
            ContentRelation.to_type == ContentType.ROLE_PLAY_SCENARIO,
            ContentRelation.to_id == role_play_scenario_id,
            ContentRelation.relation_type == RelationType.APPLIES_TO,
            Scenario.verification_status == VerificationStatus.VERIFIED,
        )
        .order_by(Scenario.version.desc())
    )
    return (await session.scalars(statement)).first()
