"""Both LangGraph workflows retrieving from a real Chroma store — ADR 0016/0017, §14, §18.

The committed Part III corpus (33 chunks) is indexed into a temporary on-disk Chroma with
deterministic word-hash vectors; the model is scripted. This proves the graphs' retrieval,
sufficiency and citation stages run on Chroma's real search, filters and scores. It does not
measure live answer quality (that needs Gemini and is reported separately).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from app.ai.citation import Facts
from app.ai.corpus import read_corpus
from app.ai.graphs import ai_teacher, scenario
from app.ai.retrieval import ChromaStore, Vector
from app.domain.rules.engine import Predicate, RequiredFact, Rule
from tests.ai_fakes import FakeProvider, answer
from tests.unit.test_chroma_store import client, hash_embedding, settings
from tests.unit.test_scenario_graph import ARRESTED, EXPLAINED, HOURS, ScriptedProvider, extraction

CORPUS = read_corpus()
# the Part III chunks this test was written for: with word-hash vectors (not meaning), more
# Parts in the store would only change which chunk ranks first, not what the graphs do
PART_III = [c for c in CORPUS.chunks.values() if c.part == "III"]
SOURCE = uuid.uuid4()
AUTH = "constitutionx-authoritative"
A22 = next(
    c.chunk_id
    for c in CORPUS.chunks.values()
    if c.article == "22" and "No person who is arrested" in c.text
)


class HashProvider(FakeProvider):
    async def embed(self, texts: list[str], *, kind: str, titles: list[str] | None = None) -> Any:
        from app.ai.client import Usage

        self.embeds += 1
        return [hash_embedding(t) for t in texts], Usage("hash", 0, 0, 0, 0)


def indexed_store(tmp_path: Path) -> ChromaStore:
    store = ChromaStore(settings(), client(tmp_path))
    vectors = [
        Vector(
            c.chunk_id, hash_embedding(c.text), {"article": c.article or "", "page": c.page or 0}
        )
        for c in PART_III
    ]
    asyncio.run(store.upsert(vectors, namespace=AUTH))
    return store


def facts() -> Facts:
    articles = frozenset(c.article for c in PART_III if c.article)
    return Facts(frozenset({SOURCE}), articles, frozenset())


def test_ai_teacher_retrieves_the_named_article_from_chroma_and_cites_it(tmp_path: Path) -> None:
    store = indexed_store(tmp_path)
    provider = HashProvider(
        [
            answer(
                ("Article 22 requires the grounds of arrest.", [A22]),
                text="Article 22 requires it.",
            )
        ]
    )

    async def none(_: Any) -> list[Any]:
        return []

    deps = ai_teacher.Deps(
        provider=provider,
        store=store,
        corpus=CORPUS,
        authoritative_namespace=AUTH,
        user_namespace="constitutionx-user-documents",
        top_k=8,
        min_score=0.05,
        budget=6000,
        verified_articles=facts().articles,
        facts=facts(),
        source_id=SOURCE,
        user_chunks=none,
        document_chunks=none,
    )
    result = asyncio.run(
        ai_teacher.run(
            deps,
            user_id="u",
            message="Article 22: must a person who is arrested be informed of the grounds?",
            history=[],
            document_ids=[],
            deadline_seconds=20,
        )
    )

    assert result.outcome == "answered"
    assert A22 in result.retrieved_ids  # found by Chroma, filtered on article 22
    assert {c["article"] for c in result.citations} == {"22"}


def test_scenario_engine_retrieves_from_chroma_and_the_rule_engine_decides(tmp_path: Path) -> None:
    store = indexed_store(tmp_path)
    rules = [
        Rule(
            "r-produce",
            "Ask to be produced before the nearest magistrate",
            "permitted",
            "Article 22(2).",
            {"article": "22"},
            all=(Predicate("arrested", "eq", True),),
            required_facts=(RequiredFact("arrested", "Were you arrested?"),),
        ),
    ]
    provider = ScriptedProvider(extraction(ARRESTED, HOURS), [EXPLAINED])
    provider.embed = HashProvider().embed  # type: ignore[method-assign]
    deps = scenario.ScenarioDeps(
        provider=provider,
        store=store,
        corpus=CORPUS,
        namespace=AUTH,
        top_k=8,
        min_score=0.05,
        budget=6000,
        verified_articles=facts().articles,
        facts=facts(),
        source_id=SOURCE,
        rules=rules,
        fact_questions={"arrested": "Was the person arrested?", "hours_in_custody": "Hours held"},
        today=date(2026, 10, 18),
    )
    run = asyncio.run(
        scenario.run(
            deps,
            "My brother was arrested yesterday and is still held by the police in custody",
            deadline_seconds=20,
        )
    )

    assert run.result["options"][0]["status"] == "permitted"  # the Rule Engine, not the model
    assert run.embedding_calls == 1  # one retrieval on Chroma
