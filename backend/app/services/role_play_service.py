"""Role Play use cases — §19, §9.5, §23, ADR 0015 (D1 serving and history, D2 XP).

The service owns the request's transaction and commits once, when the work succeeded.

**Reads.** Only served content leaves the service (a verified scenario of a verified role,
ADR 0015); an unserved scenario is 404 like an absent one. A session is visible to its owner
only; another account's session is 404, never 403, so its existence is not disclosed.

**Starting** (``POST /role-play/sessions``) resumes the owner's active session for the
scenario if one exists (200), otherwise opens one at the scenario's entry node (201).

**A decision** (``POST /role-play/sessions/{id}/decisions``, ``Idempotency-Key``), in order:

1. The fingerprint is the session id with the option id. A known key — cached result
   (Redis, non-authoritative) or durable ``request_idempotency`` row — returns the original
   result (200) if the payload matches, else 409 ``CONFLICT_IDEMPOTENCY_KEY_REUSED``.
2. Under the account's totals lock (which serializes the user's concurrent requests) the
   key is looked up again, then the session row is locked ``FOR UPDATE``.
3. ``domain/role_play/state_machine.decide`` rules on the stored state: a finished session,
   an option of another node, or a scenario no longer served is 409
   ``CONFLICT_INVALID_TRANSITION`` (REQ-RP-004/005); broken content is 500, logged by code.
4. In one transaction (REQ-RP-008, REQ-XP-005): the step with its status, delta and the
   outcome's explanation, consequence and citations as shown (history, ADR 0015); the
   session's node, recomputed score (REQ-RP-012) and, on completion, status and time; on
   completion the first-completion XP, once per user per scenario keyed to its first
   version (D2, REQ-RP-013); the streak; and the ``request_idempotency`` row. Then the
   commit, then the cache.

The LLM plays no part: status, transitions, score and XP are stored content and versioned
tables only (REQ-RP-010, REQ-RP-014).

**A written decision** (``POST /role-play/sessions/{id}/custom-decisions``, ADR 0018) is
assessed by the Scenario Engine rule set linked to the scenario, with the current node's
reviewed facts. The model call runs before the user's lock; under the lock the key is checked
again, then the analysis, the written step (assessment snapshot, ``rubric_version``
``written-1``), the score and the idempotency record are written in one transaction. It never
moves the node, never completes the session and awards no XP; clarification and coverage
gaps score 0.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.idempotency import Endpoint, ResultCache, fingerprint, key_reused
from app.db.models.enums import ContentType
from app.db.models.role_play import (
    DecisionNode,
    Role,
    RolePlayScenario,
    RolePlaySession,
    RolePlaySessionStatus,
    RolePlayStep,
)
from app.db.models.scenario import Scenario
from app.domain.gamification.xp_table import Activity
from app.domain.role_play import scoring_rubric
from app.domain.role_play import state_machine as sm
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.role_play_repo import RolePlayRepository
from app.schemas.jsonb.citation import CitationList
from app.schemas.role_play import (
    CustomDecisionResult,
    DecisionResult,
    NodeView,
    OptionItem,
    RoleItem,
    ScenarioItem,
    SessionSummary,
    SessionView,
    StepView,
    WrittenAssessment,
)
from app.services.gamification_service import GamificationService
from app.services.role_play_assessment import Situation, assess_written, linked_scenario
from app.services.scenario_service import ScenarioService, fact_questions

#: ``rubric_version`` of a written decision's step (ADR 0018).
WRITTEN_RUBRIC = "written-1"
#: Written decisions per session: keeps the session score inside the rubric's bounds.
MAX_WRITTEN = 20

_log = logging.getLogger("app.role_play")


def _integrity_fault(event: str) -> AppError:
    _log.error(event, extra={"error_code": ErrorCode.INTERNAL_ERROR.value})
    return AppError(ErrorCode.INTERNAL_ERROR)


def _invalid_transition() -> AppError:
    return AppError(ErrorCode.CONFLICT_INVALID_TRANSITION)


def _scenario_item(scenario: RolePlayScenario, role: Role) -> ScenarioItem:
    return ScenarioItem(
        id=scenario.id,
        role_id=role.id,
        role_name=role.name,
        title=scenario.title,
        description=scenario.description,
        version=scenario.version,
    )


@dataclass(frozen=True, slots=True)
class Started:
    session: SessionView
    created: bool


@dataclass(frozen=True, slots=True)
class Decided:
    result: DecisionResult
    created: bool


@dataclass(frozen=True, slots=True)
class Written:
    result: CustomDecisionResult
    created: bool


class RolePlayService:
    def __init__(
        self,
        session: AsyncSession,
        repo: RolePlayRepository,
        gamification: GamificationService,
        records: IdempotencyRepository,
        cache: ResultCache,
        settings: Settings | None = None,
        scenarios: ScenarioService | None = None,
    ) -> None:
        self._session = session
        self._repo = repo
        self._gamification = gamification
        self._records = records
        self._cache = cache
        self._settings = settings
        self._scenarios = scenarios

    # ------------------------------------------------------------------ reads

    async def list_roles(self) -> list[RoleItem]:
        return [
            RoleItem(
                id=role.id,
                name=role.name,
                description=role.description,
                constitutional_basis=role.constitutional_basis,
                powers=[] if role.powers is None else list(role.powers.items),
                limitations=[] if role.limitations is None else list(role.limitations.items),
            )
            for role in await self._repo.served_roles()
        ]

    async def list_scenarios(self) -> list[ScenarioItem]:
        return [_scenario_item(s, r) for s, r in await self._repo.served_scenarios()]

    async def get_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> SessionView:
        row = await self._repo.session(user_id, session_id)
        if row is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return await self._view(row)

    # ------------------------------------------------------------------ start

    async def start(self, user_id: uuid.UUID, scenario_id: uuid.UUID) -> Started:
        found = await self._repo.scenario(scenario_id, served_only=True)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        rewards = await self._gamification.open(user_id)  # serializes the user's starts
        active = await self._repo.active_session(user_id, scenario_id)
        if active is not None:
            view = await self._view(active)
            await self._session.commit()  # nothing written: releases the totals lock
            return Started(view, created=False)
        entry = await self._repo.start_node(scenario_id)
        if entry is None:
            raise _integrity_fault("role_play_scenario_has_no_single_entry")
        row = await self._repo.add_session(user_id, scenario_id, entry.id, rewards.now)
        self._gamification.mark_activity(rewards)
        await self._gamification.close(rewards)
        view = await self._view(row)
        await self._session.commit()
        return Started(view, created=True)

    # ------------------------------------------------------------------ decide

    async def decide(
        self, user_id: uuid.UUID, session_id: uuid.UUID, key: str, option_id: uuid.UUID
    ) -> Decided:
        payload = fingerprint({"session_id": str(session_id), "option_id": str(option_id)})
        known = await self._known(user_id, key, payload, use_cache=True)
        if known is not None:
            return Decided(known, created=False)
        rewards = await self._gamification.open(user_id)
        known = await self._known(user_id, key, payload, use_cache=False)
        if known is not None:  # a twin committed while this request waited for the lock
            return Decided(known, created=False)
        row = await self._repo.session(user_id, session_id, lock=True)
        if row is None or row.scenario_id is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        if await self._repo.scenario(row.scenario_id, served_only=True) is None:
            raise _invalid_transition()  # withdrawn or superseded since the session began
        accepted, current = await self._rule(row, option_id)
        step = await self._record_step(row, current, option_id, accepted, rewards.now)
        if accepted.completes:
            root = await self._repo.root_scenario_id(row.scenario_id)
            await self._gamification.award_first(rewards, Activity.ROLE_PLAY, root)
        self._gamification.mark_activity(rewards)
        outcome = await self._gamification.close(rewards)
        await self._records.insert(
            user_id=user_id,
            endpoint=Endpoint.ROLE_PLAY_DECISIONS,
            key=key,
            payload_fingerprint=payload,
            content_type=ContentType.ROLE_PLAY_SCENARIO,
            content_id=row.scenario_id,
            role_play_step_id=step.id,
            xp_awarded=outcome.xp_awarded,
            xp_total=outcome.xp_total,
            streak_days=outcome.streak_days,
            at=rewards.now,
        )
        result = DecisionResult(
            step=await self._step_view(step),
            session=await self._view(row),
            xp_awarded=outcome.xp_awarded,
            xp_total=outcome.xp_total,
        )
        await self._session.commit()
        await self._cache.put(
            Endpoint.ROLE_PLAY_DECISIONS, user_id, key, payload, result.model_dump(mode="json")
        )
        return Decided(result, created=True)

    # ------------------------------------------------------------------ written (ADR 0018)

    def _written_on(self) -> bool:
        s = self._settings
        return bool(
            s is not None
            and s.role_play_custom_decisions_enabled
            and s.scenario_ai_enabled
            and self._scenarios is not None
        )

    async def _assessing(self, role_play_scenario_id: uuid.UUID) -> Scenario | None:
        """The linked, verified rule set with a verified rule in effect, if written
        decisions are switched on; None otherwise."""
        if not self._written_on():
            return None
        scenario = await linked_scenario(self._session, role_play_scenario_id)
        if scenario is None:
            return None
        assert self._scenarios is not None
        rules = await self._scenarios.rules_for(scenario.id, date.today())
        return scenario if rules else None

    async def write(
        self, user_id: uuid.UUID, session_id: uuid.UUID, key: str, text: str
    ) -> Written:
        text = text.strip()
        payload = fingerprint(
            {
                "kind": "written",
                "session_id": str(session_id),
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        )
        known = await self._known_written(user_id, key, payload, use_cache=True)
        if known is not None:
            return Written(known, created=False)
        row = await self._repo.session(user_id, session_id)
        if row is None or row.scenario_id is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        scenario_id = row.scenario_id
        if (
            row.status is not RolePlaySessionStatus.ACTIVE
            or row.current_node_id is None
            or await self._repo.scenario(row.scenario_id, served_only=True) is None
        ):
            raise _invalid_transition()
        target = await self._assessing(row.scenario_id)
        if target is None:
            raise AppError(ErrorCode.CONFLICT_ASSESSMENT_NOT_AVAILABLE)
        node = await self._repo.node(row.current_node_id)
        if node is None:
            raise _integrity_fault("role_play_node_missing")
        situation = Situation.from_state(node.state)
        assert self._scenarios is not None
        prepared = await self._scenarios.prepare(
            target, text, situation.established, situation.input_questions
        )
        if prepared.result is None:  # an emergency: help leads; nothing assessed or recorded
            return Written(
                CustomDecisionResult(
                    assessment=None,
                    emergency=prepared.run.result.get("emergency"),
                    step=None,
                    session=await self._view(row),
                ),
                created=False,
            )
        assessment = assess_written(
            prepared.result.facts,
            situation,
            prepared.rules,
            fact_questions(prepared.rules),
            date.today(),
            prepared.run.conflicts,
            _model_explanation(prepared.result),
        )
        rewards = await self._gamification.open(user_id)
        known = await self._known_written(user_id, key, payload, use_cache=False)
        if known is not None:  # a twin committed while this one waited: nothing is written
            return Written(known, created=False)
        row = await self._repo.session(user_id, session_id, lock=True)
        if row is None or row.status is not RolePlaySessionStatus.ACTIVE:
            raise _invalid_transition()
        steps = await self._repo.steps(row.id)
        if sum(1 for s in steps if s.rubric_version == WRITTEN_RUBRIC) >= MAX_WRITTEN:
            raise _invalid_transition()
        self._scenarios.record(user_id, target.id, text, prepared.result)
        citations = list(
            {
                str(c.citation_id): c for clause in assessment.clauses for c in clause.citations
            }.values()
        )
        step = await self._repo.add_step(
            RolePlayStep(
                session_id=row.id,
                node_id=node.id,
                option_id=None,
                status=assessment.verdict,
                score_delta=assessment.score_delta,
                explanation_snapshot=assessment.model_dump_json(),
                consequence_snapshot="\n".join(assessment.learned) or None,
                citations_snapshot=CitationList(citations=citations),
                rubric_version=WRITTEN_RUBRIC,
                created_at=rewards.now,
                updated_at=rewards.now,
            )
        )
        deltas = [s.score_delta or 0 for s in await self._repo.steps(row.id)]
        row.session_score = scoring_rubric.session_score(deltas)
        await self._session.flush()
        outcome = await self._gamification.close(rewards)  # no activity: nothing written
        await self._records.insert(
            user_id=user_id,
            endpoint=Endpoint.ROLE_PLAY_DECISIONS,
            key=key,
            payload_fingerprint=payload,
            content_type=ContentType.ROLE_PLAY_SCENARIO,
            content_id=scenario_id,
            role_play_step_id=step.id,
            xp_awarded=0,
            xp_total=outcome.xp_total,
            streak_days=outcome.streak_days,
            at=rewards.now,
        )
        result = CustomDecisionResult(
            assessment=assessment,
            step=await self._step_view(step),
            session=await self._view(row),
            xp_awarded=0,
        )
        await self._session.commit()
        await self._cache.put(
            Endpoint.ROLE_PLAY_DECISIONS, user_id, key, payload, result.model_dump(mode="json")
        )
        return Written(result, created=True)

    async def _known_written(
        self, user_id: uuid.UUID, key: str, payload: str, *, use_cache: bool
    ) -> CustomDecisionResult | None:
        """The recorded result for a key already used (exactly as recorded), None for a new
        key; 409 for a key used with another payload, an option decision included."""
        if use_cache:
            cached = await self._cache.get(Endpoint.ROLE_PLAY_DECISIONS, user_id, key)
            if cached is not None:
                if cached.fingerprint != payload:
                    raise key_reused()
                return CustomDecisionResult.model_validate_json(json.dumps(cached.result))
        stored = await self._records.find(user_id, Endpoint.ROLE_PLAY_DECISIONS, key)
        if stored is None:
            return None
        if stored.payload_fingerprint != payload:
            raise key_reused()
        step = (
            None
            if stored.role_play_step_id is None
            else await self._repo.step(stored.role_play_step_id)
        )
        row = None if step is None else await self._repo.session(user_id, step.session_id)
        if step is None or row is None or step.rubric_version != WRITTEN_RUBRIC:
            raise _integrity_fault("role_play_replay_missing_written_step")
        view = await self._step_view(step)
        return CustomDecisionResult(
            assessment=view.assessment,
            step=view,
            session=await self._view(row),
            xp_awarded=0,
        )

    async def _rule(
        self, row: RolePlaySession, option_id: uuid.UUID
    ) -> tuple[sm.Accepted, DecisionNode]:
        current = (
            None if row.current_node_id is None else await self._repo.node(row.current_node_id)
        )
        option = await self._repo.option(option_id)
        outcome = None if option is None else await self._repo.outcome(option.id)
        next_node = (
            None
            if outcome is None or outcome.next_node_id is None
            else await self._repo.node(outcome.next_node_id)
        )
        decision = sm.decide(
            sm.Session(
                scenario_id=row.scenario_id,  # type: ignore[arg-type]  # checked by the caller
                current_node_id=row.current_node_id,
                status=sm.SessionStatus((row.status or RolePlaySessionStatus.ACTIVE).value),
                steps_taken=await self._repo.step_count(row.id),
            ),
            None if current is None else _node(current),
            None if option is None else sm.Option(option.id, option.node_id),
            None
            if outcome is None or outcome.status is None
            else sm.Outcome(
                outcome.option_id,
                sm.OutcomeStatus(outcome.status.value),
                outcome.score_delta,
                outcome.next_node_id,
            ),
            None if next_node is None else _node(next_node),
        )
        if isinstance(decision, sm.Refused):
            raise _invalid_transition()
        if isinstance(decision, sm.Defect) or current is None:
            raise _integrity_fault("role_play_content_defect")
        return decision, current

    async def _record_step(
        self,
        row: RolePlaySession,
        current: DecisionNode,
        option_id: uuid.UUID,
        accepted: sm.Accepted,
        now: object,
    ) -> RolePlayStep:
        outcome = await self._repo.outcome(option_id)
        if outcome is None:
            raise _integrity_fault("role_play_outcome_missing")
        if scoring_rubric.delta_problem(accepted.score_delta) is not None:
            raise _integrity_fault("role_play_delta_out_of_bounds")
        step = await self._repo.add_step(
            RolePlayStep(
                session_id=row.id,
                node_id=current.id,
                option_id=option_id,
                status=accepted.status.value,
                score_delta=accepted.score_delta,
                explanation_snapshot=outcome.explanation,
                consequence_snapshot=outcome.consequence,
                citations_snapshot=outcome.citations,
                rubric_version=scoring_rubric.RUBRIC_VERSION,
                created_at=now,
                updated_at=now,
            )
        )
        deltas = [s.score_delta or 0 for s in await self._repo.steps(row.id)]
        row.session_score = scoring_rubric.session_score(deltas)
        if accepted.next_node_id is not None:
            row.current_node_id = accepted.next_node_id
        if accepted.completes:
            row.status = RolePlaySessionStatus.COMPLETED
            row.completed_at = now  # type: ignore[assignment]
        await self._session.flush()
        return step

    async def _known(
        self, user_id: uuid.UUID, key: str, payload: str, *, use_cache: bool
    ) -> DecisionResult | None:
        """The original result for a key already used, None for a new key; 409 for a key
        used with another payload."""
        if use_cache:
            cached = await self._cache.get(Endpoint.ROLE_PLAY_DECISIONS, user_id, key)
            if cached is not None:
                if cached.fingerprint != payload:
                    raise key_reused()
                # JSON mode: the cached result is JSON, and its UUIDs are strings.
                return DecisionResult.model_validate_json(json.dumps(cached.result))
        stored = await self._records.find(user_id, Endpoint.ROLE_PLAY_DECISIONS, key)
        if stored is None:
            return None
        if stored.payload_fingerprint != payload:
            raise key_reused()
        step = (
            None
            if stored.role_play_step_id is None
            else await self._repo.step(stored.role_play_step_id)
        )
        row = None if step is None else await self._repo.session(user_id, step.session_id)
        if step is None or row is None:
            raise _integrity_fault("role_play_replay_missing_step")
        return DecisionResult(
            step=await self._step_view(step),
            session=await self._view(row),
            xp_awarded=stored.xp_awarded,
            xp_total=stored.xp_total,
        )

    # ------------------------------------------------------------------ views

    async def _step_view(self, step: RolePlayStep) -> StepView:
        citations = (
            [] if step.citations_snapshot is None else list(step.citations_snapshot.citations)
        )
        if step.rubric_version == WRITTEN_RUBRIC:
            try:
                assessment = WrittenAssessment.model_validate_json(step.explanation_snapshot or "")
            except ValueError:
                raise _integrity_fault("role_play_written_snapshot_invalid") from None
            return StepView(
                id=step.id,
                option_id=None,
                option_title=None,
                status=None,
                explanation=assessment.summary,
                consequence=assessment.next_action_text,
                citations=citations,
                score_delta=step.score_delta,
                created_at=step.created_at,
                kind="written",
                verdict=assessment.verdict,
                assessment=assessment,
                learned=assessment.learned,
            )
        titles = await self._repo.option_titles([] if step.option_id is None else [step.option_id])
        return StepView(
            id=step.id,
            option_id=step.option_id,
            option_title=None if step.option_id is None else titles.get(step.option_id),
            status=step.status,  # type: ignore[arg-type]
            explanation=step.explanation_snapshot,
            consequence=step.consequence_snapshot,
            citations=citations,
            score_delta=step.score_delta,
            created_at=step.created_at,
        )

    async def _view(self, row: RolePlaySession) -> SessionView:
        found = (
            None
            if row.scenario_id is None
            else await self._repo.scenario(row.scenario_id, served_only=False)
        )
        if found is None:
            raise _integrity_fault("role_play_session_without_scenario")
        steps = [await self._step_view(s) for s in await self._repo.steps(row.id)]
        current = None
        if row.status is RolePlaySessionStatus.ACTIVE and row.current_node_id is not None:
            node = await self._repo.node(row.current_node_id)
            if node is not None:
                current = NodeView(
                    id=node.id,
                    situation=node.situation,
                    is_terminal=bool(node.is_terminal),
                    options=_options(await self._repo.options(node.id)),
                )
        active = row.status is RolePlaySessionStatus.ACTIVE
        offered = (
            active
            and row.scenario_id is not None
            and (await self._assessing(row.scenario_id) is not None)
        )
        return SessionView(
            id=row.id,
            scenario=_scenario_item(*found),
            status=(row.status or RolePlaySessionStatus.ACTIVE).value,
            session_score=row.session_score,
            started_at=row.started_at,
            completed_at=row.completed_at,
            current_node=current,
            steps=steps,
            custom_decisions=offered,
            summary=_summary(steps) if row.status is RolePlaySessionStatus.COMPLETED else None,
        )


def _summary(steps: Sequence[StepView]) -> SessionSummary:
    """Computed from the steps, never stored (ADR 0018)."""
    options: dict[str, int] = {}
    written: dict[str, int] = {}
    learned: list[str] = []
    for s in steps:
        if s.kind == "written" and s.verdict is not None:
            written[s.verdict] = written.get(s.verdict, 0) + 1
            learned += s.learned or []
        elif s.status is not None:
            options[s.status] = options.get(s.status, 0) + 1
            if s.explanation:
                learned.append(s.explanation)
    return SessionSummary(
        options_by_status=options,
        written_by_verdict=written,
        educational_points=sum(s.score_delta or 0 for s in steps),
        learned=list(dict.fromkeys(learned)),
    )


def _model_explanation(result: object) -> str | None:
    """Gemini's plain wording of the options, when it gave any (kept apart from reviewed
    text; never decides a status)."""
    options = getattr(result, "options", [])
    text = " ".join(
        o.description
        for o in options
        if o.description and not o.description.startswith(("Paraphrase:", "Not enough", "The "))
    )
    return text or None


def _node(node: DecisionNode) -> sm.Node:
    return sm.Node(node.id, node.scenario_id, bool(node.is_terminal))


def _options(options: Sequence[object]) -> list[OptionItem]:
    return [
        OptionItem(id=o.id, title=o.title, action=o.action)  # type: ignore[attr-defined]
        for o in options
    ]
