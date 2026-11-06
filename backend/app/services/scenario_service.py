"""Scenario Engine — §18 (REQ-SCN-001–009), §17, proposed D7 (review), ADR 0016/0017.

free-text situation → extracted facts (states) → retrieval (Chroma) → Rule Engine decision →
grounded explanation → citation validation → disclaimer — the LangGraph workflow in
``app.ai.graphs.scenario``. This service only loads reviewed content and records the result.

- **Served content:** a scenario is listed and analysed only when it is ``verified`` and has
  at least one ``verified`` rule in effect; only verified rules ever reach the Rule Engine
  (REQ-REV-005, D7).
- **Outcomes:** a normal result is saved to ``scenario_session`` (input text, facts, result —
  the input is never logged, REQ-ACC-011). An emergency returns the help message and saves
  nothing (REQ-SCN-009). Switched off, over a ceiling or a provider down: 503; a timeout: 504.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.citation import Facts
from app.ai.client import AiError, AiTimeout
from app.ai.corpus import CorpusError, corpus
from app.ai.graphs import scenario as graph
from app.ai.runtime import AiRuntime
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.db.models.enums import VerificationStatus
from app.db.models.scenario import Scenario, ScenarioRule, ScenarioSession
from app.domain.rules.engine import Predicate, RequiredFact, Rule
from app.repositories.ai_teacher_repo import AiTeacherRepository
from app.schemas.jsonb.scenario import FactSet, ScenarioResult
from app.schemas.scenario import AnalyzeResponse, ScenarioDetail, ScenarioItem

_log = logging.getLogger("app.scenario")
VERIFIED = VerificationStatus.VERIFIED


def to_rule(row: ScenarioRule) -> Rule:
    condition = row.condition
    return Rule(
        rule_id=str(row.id),
        action=row.action or "",
        status=row.status.value if row.status else "conditional",
        explanation=row.explanation or "",
        citation=row.citation.model_dump(mode="json"),
        all=tuple(Predicate(p.fact, p.op, p.value) for p in condition.all),
        any=tuple(Predicate(p.fact, p.op, p.value) for p in condition.any),
        required_facts=tuple(
            RequiredFact(f.key, f.question)
            for f in (row.required_facts.facts if row.required_facts else [])
        ),
        priority=row.priority,
        version=row.version or "1",
        effective_date=row.effective_date,
    )


def fact_questions(rules: list[Rule]) -> dict[str, str]:
    questions: dict[str, str] = {}
    for rule in rules:
        for p in (*rule.all, *rule.any):
            questions.setdefault(p.fact, p.fact.replace("_", " "))
        for f in rule.required_facts:
            questions[f.key] = f.question
    return questions


@dataclass(frozen=True)
class Prepared:
    run: graph.ScenarioRun
    rules: list[Rule]
    result: ScenarioResult | None  # None for an emergency


class ScenarioService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        redis: RedisClient,
        runtime: AiRuntime | None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._redis = redis
        self._runtime = runtime

    async def _rules(self, scenario_id: uuid.UUID, today: date) -> list[Rule]:
        rows = (
            await self._session.execute(
                select(ScenarioRule)
                .where(
                    ScenarioRule.scenario_id == scenario_id,
                    ScenarioRule.verification_status == VERIFIED,
                )
                .order_by(ScenarioRule.priority, ScenarioRule.id)
            )
        ).scalars()
        return [to_rule(r) for r in rows if r.effective_date is None or r.effective_date <= today]

    async def rules_for(self, scenario_id: uuid.UUID, today: date) -> list[Rule]:
        """The verified rules in effect for one scenario (for composing services)."""
        return await self._rules(scenario_id, today)

    async def _served(self) -> list[Scenario]:
        scenarios = (
            await self._session.execute(
                select(Scenario)
                .where(Scenario.verification_status == VERIFIED)
                .order_by(Scenario.title)
            )
        ).scalars()
        today = date.today()
        return [s for s in scenarios if await self._rules(s.id, today)]

    def _enabled(self) -> None:
        """REQ-COST-004: switched off, every scenario endpoint is an honest 503 before any
        table is touched (so it also holds where migration 0011 is not applied)."""
        if not self._settings.scenario_ai_enabled:
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)

    async def served_list(self) -> list[ScenarioItem]:
        self._enabled()
        return [_item(s) for s in await self._served()]

    async def detail(self, scenario_id: uuid.UUID) -> ScenarioDetail:
        self._enabled()
        scenario = await self._scenario(scenario_id)
        rules = await self._rules(scenario.id, date.today())
        return ScenarioDetail(
            **_item(scenario).model_dump(),
            initial_context=scenario.initial_context,
            fact_questions=sorted(set(fact_questions(rules).values())),
        )

    async def _scenario(self, scenario_id: uuid.UUID) -> Scenario:
        scenario = await self._session.get(Scenario, scenario_id)
        if scenario is None or scenario.verification_status != VERIFIED:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        if not await self._rules(scenario.id, date.today()):
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return scenario

    async def analyze(
        self, user_id: uuid.UUID, scenario_id: uuid.UUID, situation: str
    ) -> AnalyzeResponse:
        scenario = await self._scenario(scenario_id)
        prepared = await self.prepare(scenario, situation)
        if prepared.result is None:
            return AnalyzeResponse(
                session_id=None, emergency=prepared.run.result["emergency"], result=None
            )
        record = self.record(user_id, scenario.id, situation, prepared.result)
        await self._session.commit()
        return AnalyzeResponse(session_id=record.id, emergency=None, result=prepared.result)

    async def prepare(
        self,
        scenario: Scenario,
        situation: str,
        established: Mapping[str, Any] | None = None,
        input_questions: Mapping[str, str] | None = None,
    ) -> Prepared:
        """Run the Scenario Engine on a served scenario; writes nothing (ADR 0018: a composing
        caller writes the analysis in its own transaction, after its idempotency check)."""
        s = self._settings
        if not s.scenario_ai_enabled or self._runtime is None:
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE)  # REQ-COST-004
        rules = await self._rules(scenario.id, date.today())
        started = time.perf_counter()
        try:
            run = await graph.run(
                await self._deps(rules, established or {}, input_questions or {}),
                situation,
                deadline_seconds=s.ai_graph_deadline_seconds,
            )
        except (TimeoutError, AiTimeout):
            raise AppError(ErrorCode.AI_UPSTREAM_TIMEOUT) from None
        except (AiError, CorpusError):
            raise AppError(ErrorCode.UPSTREAM_UNAVAILABLE) from None
        _log.info(
            "scenario_analysis",
            extra={
                "emergency": run.emergency,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "model_calls": len(run.usage),
                "tokens_in": sum(u.tokens_in for u in run.usage),
                "tokens_out": sum(u.tokens_out for u in run.usage),
            },
        )
        result = None if run.emergency else ScenarioResult.model_validate(run.result, strict=False)
        return Prepared(run, rules, result)

    def record(
        self, user_id: uuid.UUID, scenario_id: uuid.UUID, situation: str, result: ScenarioResult
    ) -> ScenarioSession:
        """Add the analysis to the caller's transaction (REQ-ACC-011: the text is never
        logged; it is exported and deleted with the account)."""
        row = ScenarioSession(
            user_id=user_id,
            scenario_id=scenario_id,
            input_text=situation,
            extracted_facts=FactSet(facts=result.facts),
            result=result,
        )
        self._session.add(row)
        return row

    async def _deps(
        self,
        rules: list[Rule],
        established: Mapping[str, Any] | None = None,
        input_questions: Mapping[str, str] | None = None,
    ) -> graph.ScenarioDeps:
        authoritative = corpus()
        sample = next(iter(authoritative.chunks.values()))
        repo = AiTeacherRepository(self._session)
        source = await repo.source(sample.document, sample.version)
        if source is None:
            raise CorpusError("the authoritative source row is not loaded")
        s = self._settings
        assert self._runtime is not None
        return graph.ScenarioDeps(
            provider=self._runtime.provider,
            store=self._runtime.store,
            corpus=authoritative,
            namespace=s.vector_collection,
            top_k=s.retrieval_top_k,
            min_score=s.retrieval_min_score,
            budget=s.rag_context_token_budget,
            verified_articles=await repo.verified_articles(source.id),
            facts=Facts(
                frozenset({source.id}), await repo.all_article_numbers(), await repo.case_names()
            ),
            source_id=source.id,
            rules=rules,
            # The situation's own inputs (e.g. how many Ministers a decision adds) are asked
            # too; its calculated outcomes are derived from them, never extracted (ADR 0018).
            fact_questions={**dict(input_questions or {}), **fact_questions(rules)},
            today=date.today(),
            established=dict(established or {}),
        )


def _item(s: Scenario) -> ScenarioItem:
    return ScenarioItem(
        id=s.id,
        title=s.title,
        description=s.description,
        category=s.category,
        difficulty=s.difficulty.value if s.difficulty else None,
    )
