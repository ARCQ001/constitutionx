"""Scenario Engine candidates — the committed drafts the owner reviews (D7; REQ-REV-005, §17).

``docs/content-review/scenario_candidates.json`` holds each scenario as a whole: its facts
(keys and the question asked when one is missing) and its rules, each rule with a condition
over those facts, a status, a paraphrased explanation, the verbatim quotes it relies on, and
exactly one Part III reference (``scenario_rule.citation`` holds one citation). Nothing here
reads or writes a database.

A scenario's ``review_sha256`` is the SHA-256 of its canonical JSON together with the cited
Articles' committed text fingerprints, so a decision binds to the exact draft *and* the exact
Article text it cites.

Checks (any one refuses the file): unique scenario, fact and rule keys; every fact a condition
or ``required_facts`` names is declared; every required fact appears in that rule's
condition; at least one predicate per rule; exactly one reference per rule, to a Part III
Article in the committed extraction, on a page inside that Article's printed and PDF range;
every quote found verbatim (whitespace-normalised) in that Article's committed text; a rule
whose own status is ``conditional`` states the conditions or approvals it needs
(``conditions_needed``, shown to the user), and no other rule does.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic import JsonValue as Json

from scripts.part_iii.artifact import Artifact

CANDIDATES_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "content-review" / "scenario_candidates.json"
)


class CandidateError(Exception):
    """The candidate file cannot be used; nothing is loaded."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Reference(_Strict):
    article_number: str = Field(min_length=1)
    clause: str | None
    pdf_page: int = Field(ge=1)
    printed_page: int = Field(ge=1)


class FactDef(_Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    question: str = Field(min_length=1, max_length=300)


class PredicateDef(_Strict):
    fact: str
    op: Literal["eq", "in", "gte", "lte", "exists"]
    value: Json


class ConditionDef(_Strict):
    all: tuple[PredicateDef, ...]
    any: tuple[PredicateDef, ...]


class RuleDef(_Strict):
    rule_key: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    action: str = Field(min_length=1, max_length=300)
    status: Literal["permitted", "prohibited", "conditional"]
    priority: int = Field(ge=0, le=10_000)
    condition: ConditionDef
    required_facts: tuple[str, ...]
    explanation: str = Field(min_length=1)
    quotes: tuple[str, ...]
    references: tuple[Reference, ...]
    #: Only for a ``conditional`` rule: the conditions or approvals the action needs, each a
    #: plain statement shown to the user with the explanation.
    conditions_needed: tuple[str, ...] = ()

    def stored_explanation(self) -> str:
        if not self.conditions_needed:
            return self.explanation
        needed = "; ".join(self.conditions_needed)
        return f"{self.explanation} Conditions or approvals needed: {needed}."


class RolePlayLink(_Strict):
    """The Role Play scenario this rule set assesses written decisions for (ADR 0018)."""

    title: str = Field(min_length=1)
    version: str = Field(min_length=1)


class Scenario(_Strict):
    scenario_key: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    origin: Literal["ai_generated", "authored"]
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    difficulty: Literal["beginner", "intermediate", "advanced"]
    initial_context: str = Field(min_length=1)
    version: str = Field(min_length=1, max_length=32)
    facts: tuple[FactDef, ...]
    rules: tuple[RuleDef, ...] = Field(min_length=1)
    assesses_role_play: RolePlayLink | None = None

    def articles(self) -> list[str]:
        return sorted({r.references[0].article_number for r in self.rules if r.references})

    def question(self, key: str) -> str:
        return next(f.question for f in self.facts if f.key == key)


class _File(_Strict):
    format: Literal[1]
    status: str
    scenarios: tuple[Scenario, ...]


@dataclass(frozen=True)
class CandidateScenario:
    scenario: Scenario
    review_sha256: str


@dataclass(frozen=True)
class CandidateSet:
    scenarios: tuple[CandidateScenario, ...]
    file_sha256: str

    def by_key(self) -> dict[str, CandidateScenario]:
        return {c.scenario.scenario_key: c for c in self.scenarios}


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def review_fingerprint(scenario: Scenario, part_iii: Artifact) -> str:
    texts = {n: part_iii.by_number()[n].text_sha256 for n in scenario.articles()}
    canonical = json.dumps(
        # Defaults are left out, so adding an optional field does not change any fingerprint.
        {
            "scenario": scenario.model_dump(mode="json", exclude_defaults=True),
            "article_text_sha256": texts,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _reference_problems(where: str, rule: RuleDef, part_iii: Artifact) -> list[str]:
    if len(rule.references) != 1:
        return [f"{where} needs exactly one reference (one stored citation)"]
    ref = rule.references[0]
    article = part_iii.by_number().get(ref.article_number)
    if article is None or article.omitted:
        return [f"{where} cites Article {ref.article_number}, not in the extraction"]
    problems: list[str] = []
    low, high = article.pdf_pages
    if not low <= ref.pdf_page <= high:
        problems.append(f"{where}: PDF page {ref.pdf_page} outside {low}-{high}")
    low, high = article.printed_pages
    if not low <= ref.printed_page <= high:
        problems.append(f"{where}: reference page {ref.printed_page} outside {low}-{high}")
    text = _normal(article.official_text)
    problems += [
        f"{where}: quote not verbatim in Article {ref.article_number}"
        for quote in rule.quotes
        if _normal(quote) not in text
    ]
    return problems


def _rule_problems(s: Scenario, part_iii: Artifact) -> list[str]:
    declared = {f.key for f in s.facts}
    problems: list[str] = []
    if len(declared) != len(s.facts):
        problems.append(f"{s.scenario_key}: duplicate fact keys")
    keys = [r.rule_key for r in s.rules]
    if len(set(keys)) != len(keys):
        problems.append(f"{s.scenario_key}: duplicate rule keys")
    for rule in s.rules:
        where = f"{s.scenario_key}: rule {rule.rule_key}"
        named = {p.fact for p in (*rule.condition.all, *rule.condition.any)}
        if not named:
            problems.append(f"{where} has no predicate")
        if unknown := sorted((named | set(rule.required_facts)) - declared):
            problems.append(f"{where} names undeclared facts {unknown}")
        if loose := sorted(set(rule.required_facts) - named):
            problems.append(f"{where} requires facts its condition never uses {loose}")
        if rule.status == "conditional" and not rule.conditions_needed:
            problems.append(f"{where}: a conditional rule must state the conditions_needed")
        if rule.status != "conditional" and rule.conditions_needed:
            problems.append(f"{where}: only a conditional rule states conditions_needed")
        if any(not c.strip() for c in rule.conditions_needed):
            problems.append(f"{where}: an empty condition")
        problems += _reference_problems(where, rule, part_iii)
    return problems


def set_problems(scenarios: tuple[Scenario, ...], part_iii: Artifact) -> list[str]:
    problems: list[str] = []
    keys = [s.scenario_key for s in scenarios]
    if len(set(keys)) != len(keys):
        problems.append("duplicate scenario keys")
    titles = [(s.title, s.version) for s in scenarios]
    if len(set(titles)) != len(titles):
        problems.append("two scenarios share title and version")
    for scenario in scenarios:
        problems += _rule_problems(scenario, part_iii)
    return problems


def read_candidates(part_iii: Artifact, path: Path = CANDIDATES_PATH) -> CandidateSet:
    """The checked candidate file, or ``CandidateError`` naming every problem."""
    try:
        raw = path.read_bytes()
        parsed = _File.model_validate_json(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        raise CandidateError("the candidate file cannot be read as UTF-8 text") from None
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "file" for e in error.errors()})
        raise CandidateError(f"the candidate file is invalid at {fields[:5]}") from None
    if problems := set_problems(parsed.scenarios, part_iii):
        raise CandidateError("; ".join(problems))
    return CandidateSet(
        tuple(CandidateScenario(s, review_fingerprint(s, part_iii)) for s in parsed.scenarios),
        hashlib.sha256(raw).hexdigest(),
    )
