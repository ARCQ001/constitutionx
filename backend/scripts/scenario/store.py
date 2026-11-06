"""Loading Scenario Engine drafts and applying the review ledger (D7; REQ-CNT-005/006/009).

**Load** inserts each candidate scenario as a draft (by title and version), with its rules as
draft rules: condition, status, explanation, priority, required facts (with the questions the
user is asked) and the one citation built from the approved source row. A scenario already
stored is compared with the candidate, rules included; equal is ``unchanged``, different
(an extra, missing or altered rule too) is a **conflict** and nothing is written. Loading
never updates, deletes, reviews or verifies anything, so nothing it writes is served: the
service serves a scenario only when it and at least one in-effect rule are ``verified``.

**Apply** acts on ledger decisions not yet applied, in ledger order, each in the caller's
transaction: an approval sets the scenario **and every one of its rules** ``verified`` with
the reviewer and time; ``rejected`` / ``changes_requested`` set them ``rejected`` /
``in_review``. Each applied decision appends ``submitted`` and its action to
``content_review`` for the scenario and each rule, tagged ``[scenario-ledger:<id>]``; a tag
already on the scenario means applied. An approval needs: the scenario stored exactly as the
candidate (so no rule the reviewer did not see), every cited Article ``verified`` now, and
the reviewer an existing active account. Any problem refuses every decision before anything
is written.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from app.db.models.scenario import (
    Scenario as ScenarioRow,
)
from app.db.models.scenario import (
    ScenarioDifficulty,
    ScenarioRule,
    ScenarioRuleStatus,
)
from app.schemas.jsonb.citation import Citation
from app.schemas.jsonb.scenario import RequiredFacts, RuleCondition
from scripts.role_play.store import Source, read_source
from scripts.scenario.candidates import CandidateSet, RuleDef, Scenario
from scripts.scenario.ledger import TAG_PREFIX, ScenarioDecision, ledger_problems

__all__ = ["Source", "read_source"]

_CITATION_NS = uuid.UUID("0b8f8f53-1d2e-4c55-9a77-5f3e2a9c4d61")
_ACTION = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
    "changes_requested": (ReviewAction.CHANGES_REQUESTED, VerificationStatus.IN_REVIEW),
}


def citation_for(scenario: Scenario, rule: RuleDef, source: Source) -> Citation:
    """The rule's stored citation; the id is deterministic so a reload compares equal.

    ``page`` is the **printed** page of the cited clause; the candidate file also records
    the PDF page for the reviewer.
    """
    ref = rule.references[0]
    return Citation.model_validate(
        {
            "citation_id": uuid.uuid5(_CITATION_NS, f"{scenario.scenario_key}:{rule.rule_key}"),
            "chunk_id": f"part-iii:article-{ref.article_number}{ref.clause or ''}",
            "source_id": source.id,
            "document": source.document,
            "authority": source.authority,
            "version": source.version,
            "article": ref.article_number,
            "part": "III",
            "clause": ref.clause,
            "page": ref.printed_page,
            "media_id": None,
            "start_seconds": None,
            "effective_date": source.effective_date,
        }
    )


def _rule_values(scenario: Scenario, rule: RuleDef, source: Source) -> dict[str, Any]:
    return {
        "condition": RuleCondition.model_validate(rule.condition.model_dump(mode="json")),
        "action": rule.action,
        "status": ScenarioRuleStatus(rule.status),
        "explanation": rule.stored_explanation(),
        "citation": citation_for(scenario, rule, source),
        "required_facts": RequiredFacts.model_validate(
            {"facts": [{"key": k, "question": scenario.question(k)} for k in rule.required_facts]}
        ),
        "priority": rule.priority,
        "version": scenario.version,
        "effective_date": None,
    }


def _shape(values: dict[str, Any]) -> tuple[Any, ...]:
    return (
        values["condition"].model_dump_json(),
        values["action"],
        values["status"],
        values["explanation"],
        values["citation"].model_dump_json(),
        values["required_facts"].model_dump_json() if values["required_facts"] else None,
        values["priority"],
        values["version"],
        values["effective_date"],
    )


def _scenario_values(scenario: Scenario, source: Source) -> dict[str, Any]:
    return {
        "title": scenario.title,
        "description": scenario.description,
        "category": scenario.category,
        "difficulty": ScenarioDifficulty(scenario.difficulty),
        "initial_context": scenario.initial_context,
        "source_id": source.id,
        "version": scenario.version,
    }


def _candidate_shape(scenario: Scenario, source: Source) -> tuple[Any, ...]:
    head = tuple(sorted(_scenario_values(scenario, source).items()))
    rules = sorted(_shape(_rule_values(scenario, r, source)) for r in scenario.rules)
    return (head, tuple(rules))


async def _stored_rules(session: AsyncSession, row: ScenarioRow) -> list[ScenarioRule]:
    statement = select(ScenarioRule).where(ScenarioRule.scenario_id == row.id)
    return list((await session.execute(statement)).scalars())


async def _stored_shape(session: AsyncSession, row: ScenarioRow) -> tuple[Any, ...]:
    head = tuple(sorted((k, getattr(row, k)) for k in _scenario_values_keys()))
    rules = sorted(
        _shape({k: getattr(r, k) for k in _RULE_KEYS}) for r in await _stored_rules(session, row)
    )
    return (head, tuple(rules))


_RULE_KEYS = (
    "condition",
    "action",
    "status",
    "explanation",
    "citation",
    "required_facts",
    "priority",
    "version",
    "effective_date",
)


def _scenario_values_keys() -> tuple[str, ...]:
    return (
        "title",
        "description",
        "category",
        "difficulty",
        "initial_context",
        "source_id",
        "version",
    )


async def _scenario(
    session: AsyncSession, scenario: Scenario, *, lock: bool = False
) -> ScenarioRow | None:
    statement = select(ScenarioRow).where(
        ScenarioRow.title == scenario.title, ScenarioRow.version == scenario.version
    )
    if lock:
        statement = statement.with_for_update()
    return (await session.execute(statement)).scalar_one_or_none()


@dataclass
class LoadPlan:
    inserts: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflicts

    def report(self) -> str:
        lines = [f"insert: {k}" for k in self.inserts] + [f"unchanged: {k}" for k in self.unchanged]
        lines += [f"CONFLICT: {c}" for c in self.conflicts]
        return "\n".join(lines) + "\n"


async def plan_load(session: AsyncSession, candidates: CandidateSet, source: Source) -> LoadPlan:
    plan = LoadPlan()
    for candidate in candidates.scenarios:
        scenario = candidate.scenario
        stored = await _scenario(session, scenario)
        if stored is None:
            plan.inserts.append(scenario.scenario_key)
        elif await _stored_shape(session, stored) == _candidate_shape(scenario, source):
            plan.unchanged.append(scenario.scenario_key)
        else:
            plan.conflicts.append(
                f"{scenario.scenario_key}: scenario or its rules are stored differently "
                "(corrections are new versions)"
            )
    return plan


async def apply_load(
    session: AsyncSession, candidates: CandidateSet, source: Source, plan: LoadPlan
) -> int:
    """Insert the planned drafts; returns how many scenarios were inserted."""
    if not plan.ok:
        raise ValueError("a plan with conflicts is never applied")
    by_key = candidates.by_key()
    for key in plan.inserts:
        scenario = by_key[key].scenario
        row = ScenarioRow(**_scenario_values(scenario, source))
        session.add(row)
        await session.flush()
        for rule in scenario.rules:
            session.add(ScenarioRule(scenario_id=row.id, **_rule_values(scenario, rule, source)))
        await session.flush()
    return len(plan.inserts)


# ------------------------------------------------------------------ review ledger


@dataclass
class ReviewPlan:
    apply: list[ScenarioDecision] = field(default_factory=list)
    applied: list[ScenarioDecision] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


async def _tags(session: AsyncSession, content_id: uuid.UUID) -> set[str]:
    notes = (
        await session.execute(
            select(ContentReview.notes).where(
                ContentReview.content_type == ContentType.SCENARIO,
                ContentReview.content_id == content_id,
            )
        )
    ).scalars()
    return {n.split("]", 1)[0] + "]" for n in notes if n and n.startswith(TAG_PREFIX)}


async def plan_reviews(
    session: AsyncSession,
    candidates: CandidateSet,
    entries: list[ScenarioDecision],
    source: Source,
    now: datetime | None = None,
) -> ReviewPlan:
    # one ledger holds the decisions for every candidate file (the arrest and well file, the
    # Prime Minister file); this apply plans only the decisions for the file it was given. The
    # recorder validates each line against every candidate file, so no line names an unknown key.
    entries = [e for e in entries if e.scenario_key in candidates.by_key()]
    plan = ReviewPlan(problems=ledger_problems(entries, candidates, now or datetime.now(UTC)))
    if plan.problems:
        return plan
    load = await plan_load(session, candidates, source)
    plan.problems += [f"load: {c}" for c in load.conflicts]
    plan.problems += [f"{k}: not loaded yet" for k in load.inserts]
    if plan.problems:
        return plan
    by_key = candidates.by_key()
    articles = {
        a.number: a.verification_status
        for a in (
            await session.execute(select(Article).where(Article.source_id == source.id))
        ).scalars()
    }
    pending = False
    for entry in entries:
        scenario = by_key[entry.scenario_key].scenario
        row = await _scenario(session, scenario, lock=True)
        assert row is not None  # loaded, checked above
        if entry.tag in await _tags(session, row.id):
            if pending:
                plan.problems.append(f"{entry.scenario_key}: applied after an unapplied decision")
            plan.applied.append(entry)
            continue
        pending = True
        reviewer = (
            await session.execute(select(User).where(User.email == entry.reviewer_email))
        ).scalar_one_or_none()
        if reviewer is None or reviewer.status != UserStatus.ACTIVE:
            plan.problems.append(f"{entry.scenario_key}: reviewer is not an active account")
        if entry.decision == "approved":
            unverified = [
                n for n in scenario.articles() if articles.get(n) != VerificationStatus.VERIFIED
            ]
            if unverified:
                plan.problems.append(
                    f"{entry.scenario_key}: cited Articles not verified {unverified}"
                )
        plan.apply.append(entry)
    return plan


async def apply_reviews(session: AsyncSession, candidates: CandidateSet, plan: ReviewPlan) -> int:
    if plan.problems:
        raise ValueError("a plan with problems is never applied")
    by_key = candidates.by_key()
    for entry in plan.apply:
        row = await _scenario(session, by_key[entry.scenario_key].scenario, lock=True)
        assert row is not None
        reviewer_id = (
            await session.execute(select(User.id).where(User.email == entry.reviewer_email))
        ).scalar_one()
        action, status = _ACTION[entry.decision]
        subjects: list[tuple[ContentType, Any]] = [(ContentType.SCENARIO, row)]
        subjects += [(ContentType.SCENARIO_RULE, r) for r in await _stored_rules(session, row)]
        for content_type, subject in subjects:
            subject.verification_status = status
            subject.reviewer_id = reviewer_id
            subject.reviewed_at = entry.reviewed
            for step in (ReviewAction.SUBMITTED, action):
                session.add(
                    ContentReview(
                        content_type=content_type,
                        content_id=subject.id,
                        reviewer_id=reviewer_id,
                        action=step,
                        notes=f"{entry.tag} {entry.notes}",
                    )
                )
        await session.flush()
    return len(plan.apply)


# ------------------------------------------------------------------ Role Play links (ADR 0018)


@dataclass
class LinkPlan:
    inserts: list[tuple[str, uuid.UUID, uuid.UUID]] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)  # a side is not loaded yet

    def report(self) -> str:
        lines = [f"link: {k}" for k, _, _ in self.inserts]
        lines += [f"unchanged: {k}" for k in self.unchanged]
        lines += [f"waiting (a side is not loaded): {k}" for k in self.waiting]
        return "\n".join(lines) + "\n"


async def plan_links(session: AsyncSession, candidates: CandidateSet) -> LinkPlan:
    """``scenario`` —``applies_to``→ ``role_play_scenario`` for each candidate that names the
    Role Play scenario it assesses. Inserted only when both rows exist; never updated."""
    from app.db.models.content import ContentRelation
    from app.db.models.enums import RelationType
    from app.db.models.role_play import RolePlayScenario

    plan = LinkPlan()
    for candidate in candidates.scenarios:
        s = candidate.scenario
        if s.assesses_role_play is None:
            continue
        row = await _scenario(session, s)
        target = (
            await session.execute(
                select(RolePlayScenario.id).where(
                    RolePlayScenario.title == s.assesses_role_play.title,
                    RolePlayScenario.version == s.assesses_role_play.version,
                )
            )
        ).scalar_one_or_none()
        if row is None or target is None:
            plan.waiting.append(s.scenario_key)
            continue
        exists = await session.scalar(
            select(ContentRelation.id).where(
                ContentRelation.from_type == ContentType.SCENARIO,
                ContentRelation.from_id == row.id,
                ContentRelation.to_type == ContentType.ROLE_PLAY_SCENARIO,
                ContentRelation.to_id == target,
                ContentRelation.relation_type == RelationType.APPLIES_TO,
            )
        )
        if exists:
            plan.unchanged.append(s.scenario_key)
        else:
            plan.inserts.append((s.scenario_key, row.id, target))
    return plan


async def apply_links(session: AsyncSession, plan: LinkPlan) -> int:
    from app.db.models.content import ContentRelation
    from app.db.models.enums import RelationType

    for _, scenario_id, target in plan.inserts:
        session.add(
            ContentRelation(
                from_type=ContentType.SCENARIO,
                from_id=scenario_id,
                to_type=ContentType.ROLE_PLAY_SCENARIO,
                to_id=target,
                relation_type=RelationType.APPLIES_TO,
            )
        )
    await session.flush()
    return len(plan.inserts)
