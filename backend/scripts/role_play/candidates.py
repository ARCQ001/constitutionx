"""Role Play candidate scenarios — the committed drafts the owner reviews (ADR 0015, §19).

``docs/content-review/role_play_candidates.json`` holds each scenario as a whole: its role,
nodes, options and one outcome per option, each outcome citing Part III clauses by Article,
clause and page. Nothing here reads or writes a database.

A scenario's ``review_sha256`` is the SHA-256 of its canonical JSON (keys sorted, no
whitespace) together with the cited Articles' committed text fingerprints, so a decision
binds to exactly the text the reviewer saw *and* to the Article text it cites.

Checks (any one refuses the file): unique keys; exactly one start node (the one non-terminal
node no outcome leads to); at least one terminal node, every non-terminal node with an
option, every outcome leading to a node of the same scenario; every node reachable from the
start and every path ending at a terminal node within ``MAX_STEPS`` (no cycles); deltas
within the rubric; at least one reference per outcome, each to a Part III Article in the
committed extraction, on a page inside that Article's printed and PDF page range.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.domain.role_play.scoring_rubric import MAX_DELTA, MAX_STEPS, MIN_DELTA
from scripts.part_iii.artifact import Artifact

CANDIDATES_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "content-review" / "role_play_candidates.json"
)

Key = str


class CandidateError(Exception):
    """The candidate file cannot be used; nothing is loaded."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Reference(_Strict):
    article_number: str = Field(min_length=1)
    clause: str | None
    pdf_page: int = Field(ge=1)
    printed_page: int = Field(ge=1)


class Outcome(_Strict):
    status: Literal["permitted", "prohibited", "conditional"]
    explanation: str = Field(min_length=1)
    consequence: str = Field(min_length=1)
    next: Key
    score_delta: int
    references: tuple[Reference, ...]


class Option(_Strict):
    key: Key = Field(min_length=1)
    node: Key
    order: int = Field(ge=0)
    title: str = Field(min_length=1)
    action: str = Field(min_length=1)
    outcome: Outcome


class DerivationInput(_Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    question: str = Field(min_length=1, max_length=300)


class Derivation(_Strict):
    """A decision-dependent outcome the situation calculates (ADR 0018): ``key`` = the sum of
    ``sum_of`` (situation facts or whole-number inputs from the learner's own words). If an
    ``unless`` input is stated true, the outcome is outside what the situation supports and is
    left undetermined, with ``unless_reason`` shown."""

    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    sum_of: tuple[str, ...] = Field(min_length=1)
    inputs: tuple[DerivationInput, ...] = ()
    unless: tuple[str, ...] = ()
    unless_reason: str | None = None


class Node(_Strict):
    key: Key = Field(min_length=1)
    situation: str = Field(min_length=1)
    terminal: bool
    #: Reviewed facts this situation sets for written decisions (ADR 0018): stored in
    #: ``decision_node.state.variables``, never extracted from or overwritten by the text.
    established: dict[str, str | int | bool] | None = None
    #: Decision-dependent outcomes calculated from situation facts and the learner's inputs.
    derivations: tuple[Derivation, ...] = ()
    #: Actions (by name) always applicable in this situation, whatever the learner mentions.
    duties: tuple[str, ...] = ()


class Limitation(_Strict):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    article_refs: tuple[str, ...]
    # Optional profile fields (ADR 0018), written from the reviewed role profile.
    kind: (
        Literal["power", "responsibility", "limit", "prohibited", "requires_approval", "who_holds"]
        | None
    ) = None
    holder: (
        Literal[
            "individual_office", "council_of_ministers", "president", "parliament", "constitution"
        ]
        | None
    ) = None
    requires: str | None = None


class RoleCandidate(_Strict):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    constitutional_basis: str = Field(min_length=1)
    powers: tuple[Limitation, ...]
    limitations: tuple[Limitation, ...]


class Scenario(_Strict):
    scenario_key: Key = Field(min_length=1)
    origin: Literal["ai_generated", "human_authored"]
    role: RoleCandidate
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    version: str = Field(min_length=1)
    nodes: tuple[Node, ...]
    options: tuple[Option, ...]

    def start(self) -> Node:
        targets = {o.outcome.next for o in self.options}
        (start,) = [n for n in self.nodes if not n.terminal and n.key not in targets]
        return start

    def articles(self) -> list[str]:
        return sorted({r.article_number for o in self.options for r in o.outcome.references})


class _File(_Strict):
    format: Literal[1]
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


def review_fingerprint(scenario: Scenario, part_iii: Artifact) -> str:
    texts = {n: part_iii.by_number()[n].text_sha256 for n in scenario.articles()}
    canonical = json.dumps(
        # Defaults are left out, so an optional field added later changes no fingerprint.
        {
            "scenario": scenario.model_dump(mode="json", exclude_defaults=True),
            "article_text_sha256": texts,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _situation_problems(s: Scenario) -> list[str]:
    """Every derivation names inputs or situation facts it can sum; an ``unless`` needs a
    reason and an input question."""
    problems: list[str] = []
    for node in s.nodes:
        known = set(node.established or {})
        for d in node.derivations:
            inputs = {i.key for i in d.inputs}
            where = f"{s.scenario_key}: node {node.key} derives {d.key}"
            if missing := sorted(set(d.sum_of) - known - inputs):
                problems.append(f"{where} from undeclared facts {missing}")
            if d.key in known:
                problems.append(f"{where}, which the situation also sets")
            if d.unless and not d.unless_reason:
                problems.append(f"{where}: an unless needs its reason")
            if missing_q := sorted(set(d.unless) - inputs):
                problems.append(f"{where}: unless facts need input questions {missing_q}")
    return problems


def _tree_problems(s: Scenario) -> list[str]:
    where = s.scenario_key
    problems: list[str] = []
    nodes = {n.key: n for n in s.nodes}
    if len(nodes) != len(s.nodes):
        problems.append(f"{where}: duplicate node keys")
    if len({o.key for o in s.options}) != len(s.options):
        problems.append(f"{where}: duplicate option keys")
    targets = {o.outcome.next for o in s.options}
    starts = [n for n in s.nodes if not n.terminal and n.key not in targets]
    if len(starts) != 1:
        problems.append(f"{where}: needs exactly one start node, found {len(starts)}")
    if not any(n.terminal for n in s.nodes):
        problems.append(f"{where}: no terminal node")
    problems += _option_problems(s, nodes)
    for node in s.nodes:
        if not node.terminal and not any(o.node == node.key for o in s.options):
            problems.append(f"{where}: node {node.key} has no option (REQ-RP-007)")
    if problems or len(starts) != 1:
        return problems
    return problems + _path_problems(s, starts[0].key, nodes)


def _option_problems(s: Scenario, nodes: dict[str, Node]) -> list[str]:
    where = s.scenario_key
    problems: list[str] = []
    for option in s.options:
        node = nodes.get(option.node)
        if node is None or node.terminal:
            problems.append(f"{where}: option {option.key} is not on a non-terminal node")
        if option.outcome.next not in nodes:
            problems.append(f"{where}: option {option.key} leads to an unknown node")
        if not MIN_DELTA <= option.outcome.score_delta <= MAX_DELTA:
            problems.append(f"{where}: option {option.key} delta outside the rubric")
        if not option.outcome.references:
            problems.append(f"{where}: option {option.key} cites nothing (REQ-RP-006)")
    return problems


def _path_problems(s: Scenario, start: Key, nodes: dict[str, Node]) -> list[str]:
    edges = {k: [o.outcome.next for o in s.options if o.node == k] for k in nodes}
    seen: set[str] = set()

    def walk(key: str, depth: int, path: frozenset[str]) -> str | None:
        seen.add(key)
        if key in path:
            return f"{s.scenario_key}: a cycle through node {key}"
        if depth > MAX_STEPS:
            return f"{s.scenario_key}: a path longer than {MAX_STEPS} steps"
        for nxt in edges[key]:
            if (problem := walk(nxt, depth + 1, path | {key})) is not None:
                return problem
        return None

    problems = [p for p in [walk(start, 0, frozenset())] if p is not None]
    unreachable = sorted(set(nodes) - seen)
    if unreachable:
        problems.append(f"{s.scenario_key}: unreachable nodes {unreachable}")
    return problems


def _reference_problems(s: Scenario, part_iii: Artifact) -> list[str]:
    articles = part_iii.by_number()
    problems: list[str] = []
    for option in s.options:
        for ref in option.outcome.references:
            article = articles.get(ref.article_number)
            where = f"{s.scenario_key}: option {option.key} cites Article {ref.article_number}"
            if article is None or article.omitted:
                problems.append(f"{where}, not in the Part III extraction")
                continue
            low, high = article.pdf_pages
            if not low <= ref.pdf_page <= high:
                problems.append(f"{where} on PDF page {ref.pdf_page}, outside {low}-{high}")
            low, high = article.printed_pages
            if not low <= ref.printed_page <= high:
                problems.append(
                    f"{where} on reference page {ref.printed_page}, outside {low}-{high}"
                )
    return problems


def set_problems(scenarios: tuple[Scenario, ...], part_iii: Artifact) -> list[str]:
    problems: list[str] = []
    keys = [s.scenario_key for s in scenarios]
    if len(set(keys)) != len(keys):
        problems.append("duplicate scenario keys")
    titles = [(s.role.name, s.title, s.version) for s in scenarios]
    if len(set(titles)) != len(titles):
        problems.append("two scenarios share role, title and version")
    for scenario in scenarios:
        problems += (
            _tree_problems(scenario)
            + _reference_problems(scenario, part_iii)
            + _situation_problems(scenario)
        )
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
