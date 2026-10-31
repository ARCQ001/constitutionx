"""Loading Role Play drafts and applying the review ledger (ADR 0015 D1; REQ-CNT-005/006/009).

**Load** inserts each candidate scenario as a draft: its role (by name) if absent, then the
scenario, nodes, options and outcomes, with citations built from the approved source row.
A role or scenario already stored is compared with the candidate; equal is ``unchanged``,
different is a **conflict** and nothing is written. Loading never deletes, reviews or verifies
anything, so nothing it writes is served. One exception to "never updates", only with
``supersede_drafts``: a stored scenario that differs and is still a draft nobody reviewed or
played is kept, its version relabelled ``<version>-superseded-<id>``, and the candidate is
inserted as the version that supersedes it (``supersedes_id``), since the candidate's version
is part of its fingerprint.

**Apply** acts on ledger decisions not yet applied, in ledger order, each in the caller's
transaction: an approval sets the scenario ``verified`` with the reviewer and time, and its
role too if it is still a draft; ``rejected`` and ``changes_requested`` set the scenario
``rejected`` / ``in_review``. Each applied decision appends ``submitted`` and its action to
``content_review`` with a ``[role-play-ledger:<id>]`` tag; a tag already present means
applied. An approval needs: the scenario stored exactly as the candidate, every cited
Article ``verified`` now, and the reviewer an existing active account. Any problem refuses
every decision before anything is written.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview, ContentSource
from app.db.models.enums import ContentType, ReviewAction, UserStatus, VerificationStatus
from app.db.models.identity import User
from app.db.models.role_play import (
    DecisionNode,
    DecisionOption,
    DecisionOutcome,
    DecisionOutcomeStatus,
    Role,
    RolePlayScenario,
    RolePlaySession,
)
from app.schemas.jsonb.citation import CitationList
from app.schemas.jsonb.content import LimitationList, PowerList
from app.schemas.jsonb.role_play import RoleplayState
from scripts.part_iii.source import SOURCE_ROW
from scripts.role_play.candidates import CandidateSet, Limitation, Scenario
from scripts.role_play.ledger import TAG_PREFIX, ScenarioDecision, ledger_problems

_CITATION_NS = uuid.UUID("6f1c3b2e-6a51-4c8e-9a3f-2d7c0e6b9a10")
_ACTION = {
    "approved": (ReviewAction.APPROVED, VerificationStatus.VERIFIED),
    "rejected": (ReviewAction.REJECTED, VerificationStatus.REJECTED),
    "changes_requested": (ReviewAction.CHANGES_REQUESTED, VerificationStatus.IN_REVIEW),
}


@dataclass(frozen=True)
class Source:
    id: uuid.UUID
    document: str
    authority: str
    version: str
    effective_date: Any


async def read_source(session: AsyncSession, *, lock: bool) -> Source | None:
    statement = select(ContentSource).where(
        ContentSource.document == SOURCE_ROW["document"],
        ContentSource.version == SOURCE_ROW["version"],
    )
    row = (
        await session.execute(statement.with_for_update() if lock else statement)
    ).scalar_one_or_none()
    if row is None:
        return None
    return Source(row.id, row.document, row.authority, row.version, row.effective_date)


def citations_for(scenario: Scenario, option_key: str, source: Source) -> CitationList:
    """The stored citations of one outcome; ids are deterministic so a reload compares equal.

    ``page`` is the **printed** page of the cited clause (what a reader finds in the book);
    the candidate file also records the PDF page for the reviewer.
    """
    option = next(o for o in scenario.options if o.key == option_key)
    return CitationList.model_validate(
        {
            "citations": [
                {
                    "citation_id": uuid.uuid5(
                        _CITATION_NS, f"{scenario.scenario_key}:{option_key}:{index}"
                    ),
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
                for index, ref in enumerate(option.outcome.references)
            ]
        }
    )


def _items(items: tuple[Limitation, ...]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in items:
        item: dict[str, Any] = {
            "title": i.title,
            "description": i.description,
            "article_refs": list(i.article_refs),
            "citation_chunk_id": None,
        }
        # Profile fields only when set, so roles without them are stored exactly as before.
        item.update({k: v for k in ("kind", "holder", "requires") if (v := getattr(i, k))})
        out.append(item)
    return out


def _state(node: Any) -> RoleplayState | None:
    """A situation's reviewed facts, derivations and duties as node state (ADR 0018):
    facts in ``variables``; ``derive:{json}`` and ``duty:<action>`` in ``flags``. None when
    the situation sets none of them."""
    established = node.established or {}
    flags = [
        "derive:" + json.dumps(d.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        for d in node.derivations
    ] + [f"duty:{a}" for a in node.duties]
    if not established and not flags:
        return None
    return RoleplayState.model_validate({"variables": established, "flags": flags, "turn": 0})


def _canonical(state: RoleplayState | None) -> str | None:
    """Key order is not meaning: PostgreSQL JSONB re-orders object keys on storage."""
    if state is None:
        return None
    return json.dumps(state.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def _state_json(node: Any) -> str | None:
    return _canonical(_state(node))


def _role_values(scenario: Scenario) -> dict[str, Any]:
    role = scenario.role
    return {
        "name": role.name,
        "description": role.description,
        "constitutional_basis": role.constitutional_basis,
        "powers": PowerList.model_validate({"items": _items(role.powers)}),
        "limitations": LimitationList.model_validate({"items": _items(role.limitations)}),
    }


def _candidate_shape(scenario: Scenario, source: Source) -> tuple[Any, ...]:
    situation = {n.key: n.situation for n in scenario.nodes}
    nodes = sorted((n.situation, n.terminal, _state_json(n)) for n in scenario.nodes)
    options = sorted(
        (
            situation[o.node],
            o.order,
            o.title,
            o.action,
            o.outcome.status,
            o.outcome.explanation,
            o.outcome.consequence,
            situation[o.outcome.next],
            o.outcome.score_delta,
            citations_for(scenario, o.key, source).model_dump_json(),
        )
        for o in scenario.options
    )
    return (scenario.description, tuple(nodes), tuple(options))


async def _stored_shape(session: AsyncSession, scenario_row: RolePlayScenario) -> tuple[Any, ...]:
    nodes = (
        (
            await session.execute(
                select(DecisionNode).where(DecisionNode.scenario_id == scenario_row.id)
            )
        )
        .scalars()
        .all()
    )
    situation = {n.id: n.situation for n in nodes}
    rows = (
        await session.execute(
            select(DecisionOption, DecisionOutcome)
            .join(DecisionOutcome, DecisionOutcome.option_id == DecisionOption.id)
            .where(DecisionOption.node_id.in_(list(situation)))
        )
    ).all()
    options = sorted(
        (
            situation[option.node_id],
            option.order_index,
            option.title,
            option.action,
            outcome.status.value if outcome.status else None,
            outcome.explanation,
            outcome.consequence,
            situation.get(outcome.next_node_id) if outcome.next_node_id else None,
            outcome.score_delta,
            outcome.citations.model_dump_json(),
        )
        for option, outcome in rows
    )
    return (
        scenario_row.description,
        tuple(
            sorted(
                (
                    n.situation,
                    bool(n.is_terminal),
                    _canonical(n.state),
                )
                for n in nodes
            )
        ),
        tuple(options),
    )


async def _role(session: AsyncSession, name: str) -> Role | None:
    return (await session.execute(select(Role).where(Role.name == name))).scalar_one_or_none()


async def _scenario(
    session: AsyncSession, role_id: uuid.UUID, scenario: Scenario, *, lock: bool = False
) -> RolePlayScenario | None:
    statement = select(RolePlayScenario).where(
        RolePlayScenario.role_id == role_id,
        RolePlayScenario.title == scenario.title,
        RolePlayScenario.version == scenario.version,
    )
    if lock:
        statement = statement.with_for_update()
    return (await session.execute(statement)).scalar_one_or_none()


def _role_matches(row: Role, scenario: Scenario) -> bool:
    values = _role_values(scenario)
    return all(getattr(row, key) == value for key, value in values.items())


@dataclass
class LoadPlan:
    inserts: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    # inserts whose stored draft (same role, title and version) is kept, relabelled, as the
    # version the new row supersedes
    supersedes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflicts

    def report(self) -> str:
        lines = [
            f"insert: {k}" + (" (supersedes the stored draft)" if k in self.supersedes else "")
            for k in self.inserts
        ]
        lines += [f"unchanged: {k}" for k in self.unchanged]
        lines += [f"CONFLICT: {c}" for c in self.conflicts]
        return "\n".join(lines) + "\n"


async def _replaceable_draft(session: AsyncSession, row: RolePlayScenario) -> bool:
    """A draft never reviewed, never played and not yet superseded."""
    if row.verification_status != VerificationStatus.DRAFT:
        return False
    reviews = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(
            ContentReview.content_type == ContentType.ROLE_PLAY_SCENARIO,
            ContentReview.content_id == row.id,
        )
    )
    sessions = await session.scalar(
        select(func.count())
        .select_from(RolePlaySession)
        .where(RolePlaySession.scenario_id == row.id)
    )
    successors = await session.scalar(
        select(func.count())
        .select_from(RolePlayScenario)
        .where(RolePlayScenario.supersedes_id == row.id)
    )
    return not (reviews or sessions or successors)


async def plan_load(
    session: AsyncSession,
    candidates: CandidateSet,
    source: Source,
    *,
    supersede_drafts: bool = False,
) -> LoadPlan:
    plan = LoadPlan()
    for candidate in candidates.scenarios:
        scenario = candidate.scenario
        key = scenario.scenario_key
        role = await _role(session, scenario.role.name)
        if role is not None and not _role_matches(role, scenario):
            plan.conflicts.append(f"{key}: role {scenario.role.name!r} is stored differently")
            continue
        stored = None if role is None else await _scenario(session, role.id, scenario)
        if stored is None:
            plan.inserts.append(key)
        elif await _stored_shape(session, stored) == _candidate_shape(scenario, source):
            plan.unchanged.append(key)
        elif supersede_drafts and await _replaceable_draft(session, stored):
            plan.inserts.append(key)
            plan.supersedes.append(key)
        else:
            plan.conflicts.append(
                f"{key}: scenario is stored differently (corrections are new versions)"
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
        role = await _role(session, scenario.role.name)
        if role is None:
            role = Role(source_id=source.id, **_role_values(scenario))
            session.add(role)
            await session.flush()
        old = None
        if key in plan.supersedes:
            old = await _scenario(session, role.id, scenario, lock=True)
            if old is None or not await _replaceable_draft(session, old):
                raise ValueError(f"{key}: the stored draft changed since the plan")
            # the old draft keeps its content under a version label of its own, so the reviewed
            # version can carry the candidate's version (part of its fingerprint)
            old.version = f"{old.version}-superseded-{old.id.hex[:8]}"
            await session.flush()
        row = RolePlayScenario(
            role_id=role.id,
            title=scenario.title,
            description=scenario.description,
            version=scenario.version,
            supersedes_id=old.id if old else None,
        )
        session.add(row)
        await session.flush()
        nodes: dict[str, DecisionNode] = {}
        for node in scenario.nodes:
            nodes[node.key] = DecisionNode(
                scenario_id=row.id,
                situation=node.situation,
                is_terminal=node.terminal,
                state=_state(node),
            )
            session.add(nodes[node.key])
        await session.flush()
        for option in scenario.options:
            option_row = DecisionOption(
                node_id=nodes[option.node].id,
                title=option.title,
                action=option.action,
                order_index=option.order,
            )
            session.add(option_row)
            await session.flush()
            session.add(
                DecisionOutcome(
                    option_id=option_row.id,
                    status=DecisionOutcomeStatus(option.outcome.status),
                    explanation=option.outcome.explanation,
                    consequence=option.outcome.consequence,
                    next_node_id=nodes[option.outcome.next].id,
                    score_delta=option.outcome.score_delta,
                    citations=citations_for(scenario, option.key, source),
                )
            )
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
                ContentReview.content_type == ContentType.ROLE_PLAY_SCENARIO,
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
        role = await _role(session, scenario.role.name)
        row = await _scenario(session, role.id, scenario, lock=True) if role else None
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
        scenario = by_key[entry.scenario_key].scenario
        role = await _role(session, scenario.role.name)
        assert role is not None
        row = await _scenario(session, role.id, scenario, lock=True)
        assert row is not None
        reviewer_id = (
            await session.execute(select(User.id).where(User.email == entry.reviewer_email))
        ).scalar_one()
        action, status = _ACTION[entry.decision]
        row.verification_status = status
        row.reviewer_id = reviewer_id
        row.reviewed_at = entry.reviewed
        subjects: list[tuple[ContentType, uuid.UUID]] = [(ContentType.ROLE_PLAY_SCENARIO, row.id)]
        if entry.decision == "approved" and role.verification_status != VerificationStatus.VERIFIED:
            role.verification_status = VerificationStatus.VERIFIED
            role.reviewer_id = reviewer_id
            role.reviewed_at = entry.reviewed
            subjects.append((ContentType.ROLE, role.id))
        for content_type, content_id in subjects:
            for step in (ReviewAction.SUBMITTED, action):
                session.add(
                    ContentReview(
                        content_type=content_type,
                        content_id=content_id,
                        reviewer_id=reviewer_id,
                        action=step,
                        notes=f"{entry.tag} {entry.notes}",
                    )
                )
        await session.flush()
    return len(plan.apply)
