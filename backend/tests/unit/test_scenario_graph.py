"""The Scenario Engine graph with fake providers — §18 (REQ-SCN-002–009), §17; ADR 0016."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from typing import Any

from app.ai.citation import Facts
from app.ai.corpus import read_corpus
from app.ai.graphs.scenario import (
    DISCLAIMER,
    EMERGENCY,
    Explanation,
    ExtractedFact,
    Extraction,
    OptionText,
    Provision,
    ScenarioDeps,
    run,
)
from app.ai.retrieval import Match
from app.domain.rules.engine import Predicate, RequiredFact, Rule
from app.schemas.jsonb.scenario import ScenarioResult
from tests.ai_fakes import FakeProvider, FakeStore

CORPUS = read_corpus()
A22 = next(c.chunk_id for c in CORPUS.chunks.values() if c.article == "22")
SOURCE = uuid.uuid4()
CITATION = {
    "citation_id": str(uuid.uuid4()),
    "chunk_id": A22,
    "source_id": str(SOURCE),
    "document": "The Constitution of India",
    "authority": "Fixture",
    "version": "2026-05-01",
    "article": "22",
    "part": "III",
    "clause": "(2)",
    "page": 12,
    "media_id": None,
    "start_seconds": None,
    "effective_date": None,
}
RULES = [
    Rule(
        "r-produce",
        "Ask to be produced before the nearest magistrate",
        "permitted",
        "Article 22(2) requires production within twenty-four hours.",
        CITATION,
        all=(Predicate("arrested", "eq", True),),
        required_facts=(RequiredFact("arrested", "Were you arrested?"),),
    ),
    Rule(
        "r-hold",
        "Being held over 24 hours without a magistrate",
        "prohibited",
        "Article 22(2) forbids it without a magistrate's authority.",
        CITATION,
        all=(Predicate("arrested", "eq", True), Predicate("hours_in_custody", "gte", 24)),
        required_facts=(RequiredFact("hours_in_custody", "How many hours have you been held?"),),
    ),
]
TEXT = "My brother was arrested yesterday morning and the police still have him at the station."


class ScriptedProvider(FakeProvider):
    def __init__(self, extraction: Extraction, explanations: list[Any] | None = None) -> None:
        super().__init__(answers=[])
        self.extraction = extraction
        self.explanations = explanations or []

    async def generate_json(
        self, *, system: str, content: str, schema: Any, fast: bool = False
    ) -> Any:
        from app.ai.client import Generated
        from tests.ai_fakes import USAGE

        self.calls.append((schema.__name__, system, content))
        if schema is Extraction:
            return Generated(self.extraction, USAGE)
        return Generated(self.explanations.pop(0), USAGE)


def deps(provider: FakeProvider, store: FakeStore) -> ScenarioDeps:
    return ScenarioDeps(
        provider=provider,
        store=store,
        corpus=CORPUS,
        namespace="auth",
        top_k=8,
        min_score=0.5,
        budget=6000,
        verified_articles=frozenset({"22"}),
        facts=Facts(frozenset({SOURCE}), frozenset({"22"}), frozenset()),
        source_id=SOURCE,
        rules=RULES,
        fact_questions={
            "arrested": "Was the person arrested?",
            "hours_in_custody": "Hours held so far",
        },
        today=date(2026, 10, 17),
    )


def extraction(*facts: ExtractedFact, emergency: bool = False) -> Extraction:
    return Extraction(
        situation_summary="A relative was arrested and is still held.",
        facts=list(facts),
        issues=["arrest"],
        emergency=emergency,
    )


ARRESTED = ExtractedFact(
    key="arrested", value=True, state="provided", evidence_span="was arrested yesterday"
)
HOURS = ExtractedFact(
    key="hours_in_custody", value=26, state="provided", evidence_span="since yesterday morning"
)
EXPLAINED = Explanation(
    provisions=[
        Provision(article="22", why="Article 22 covers arrest and custody.", chunk_ids=[A22])
    ],
    options=[
        OptionText(
            action="Ask to be produced before the nearest magistrate",
            description="You can ask that he be taken before a magistrate.",
        )
    ],
    uncertainty_notes=["The exact hours matter."],
    instructions_found_in_data=False,
)


def go(provider: FakeProvider, store: FakeStore, text: str = TEXT) -> Any:
    return asyncio.run(run(deps(provider, store), text, deadline_seconds=10))


def test_the_rule_engine_sets_every_status_and_the_result_fits_section_18_2() -> None:
    provider = ScriptedProvider(extraction(ARRESTED, HOURS), [EXPLAINED])
    result = go(provider, FakeStore({"auth": [Match(A22, 0.9)]})).result

    ScenarioResult.model_validate(result, strict=False)  # §18.2 shape
    statuses = {o["title"]: o["status"] for o in result["options"]}
    assert statuses["Ask to be produced before the nearest magistrate"] == "permitted"
    # "since yesterday morning" is not in the text, so hours are only inferred (REQ-SCN-005).
    # An assumed fact neither establishes nor excludes a condition: undetermined, and asked.
    assert statuses["Being held over 24 hours without a magistrate"] == "unknown"
    assert "hours_in_custody" in result["fact_dependencies"]
    assert result["disclaimer"] == DISCLAIMER
    assert [p["article"] for p in result["applicable_provisions"]] == ["22"]


def test_a_missing_fact_is_asked_about_never_assumed() -> None:
    provider = ScriptedProvider(extraction(ARRESTED), [EXPLAINED])
    result = go(provider, FakeStore({"auth": [Match(A22, 0.9)]})).result
    held = next(o for o in result["options"] if o["title"].startswith("Being held"))
    assert held["status"] == "unknown"
    assert "How many hours have you been held?" in result["clarifying_questions"]


def test_an_emergency_leads_with_real_world_help_and_stops() -> None:
    provider = ScriptedProvider(extraction(ARRESTED, emergency=True))
    store = FakeStore()
    out = go(provider, store, "Help me now, he is bleeding at the station")
    assert out.emergency and out.result == {"emergency": EMERGENCY}
    assert store.queries == [] and len(provider.calls) == 1


def test_no_retrieved_context_means_no_explanation_call() -> None:
    provider = ScriptedProvider(extraction(ARRESTED, HOURS))
    result = go(provider, FakeStore({"auth": []})).result
    assert [c[0] for c in provider.calls] == ["Extraction"]
    assert result["applicable_provisions"] == []
    assert result["options"][0]["description"].startswith("Article 22(2)")  # the rule's own text


def test_a_fabricated_provision_is_retried_then_dropped() -> None:
    fake = Explanation(
        provisions=[Provision(article="32", why="Article 32.", chunk_ids=["invented"])],
        options=[],
        uncertainty_notes=[],
        instructions_found_in_data=False,
    )
    provider = ScriptedProvider(extraction(ARRESTED, HOURS), [fake, fake])
    result = go(provider, FakeStore({"auth": [Match(A22, 0.9)]})).result
    assert result["applicable_provisions"] == []
    assert len(provider.calls) == 3  # extract + explain + one stricter explain


def test_provision_articles_are_normalised_as_the_model_writes_them() -> None:
    from app.ai.graphs.scenario import provision_article

    assert [
        provision_article(x) for x in ["Article 22(1)", "Art. 22", "22", "Articles 21 and 22"]
    ] == [
        "22",
        "22",
        "22",
        None,
    ]
