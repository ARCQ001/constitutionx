"""Bounded live check with real Gemini, isolated from the running app — ADR 0016/0017, §36.4.

Run from ``backend/`` with the demo environment (it reads GEMINI_API_KEY privately)::

    python -m scripts.live_check --plan            # what would be sent; no provider call
    python -m scripts.live_check --stage small     # ~6 chunks, a few questions
    python -m scripts.live_check --stage expand    # all Part III chunks + the eval set

Isolation: vectors go to a separate on-disk Chroma store (``data/chroma-live-eval``) in
collections prefixed ``eval-``, stamped with the real Gemini model — never the running app's
store, and never hash vectors. No database is used: the graphs get the committed Part III
corpus, treat its Articles as verified for this check, and use a placeholder source id.

What is sent to Gemini (all public): Part III chunk text for document embeddings; the eval
questions for query embeddings; for answers, the question and the retrieved Part III excerpts.
Nothing private, no user document, no user id. A provider error (quota exhausted included)
stops the run immediately; there is no retry and no paid fallback.

Writes ``tests/eval/live-<stage>-<model>.json`` (outcomes, citations, scores, latency, token
counts — no key, no headers).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.ai.citation import Facts
from app.ai.client import AiError, GeminiClient, Usage
from app.ai.corpus import read_corpus
from app.ai.graphs import ai_teacher, scenario
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore, Vector
from app.core.config import get_settings
from app.core.redis import RedisClient
from app.domain.rules.engine import Predicate, RequiredFact, Rule
from scripts.calibrate_retrieval import best_threshold, read_questions

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "data" / "chroma-live-eval"
SMALL_ARTICLES = {"14", "19", "21", "22"}
SMALL_QUESTIONS = [
    "p03",
    "p11",
    "p17",
    "p19",
    "p20",
    "p41",
    "p47",
    "p48",
    "n01",
    "n03",
    "n08",
    "a01",
]
ANSWER_QUESTIONS = ["p17", "p41", "p48", "n01", "a01"]
SITUATION = (
    "My brother was arrested yesterday morning and the police have not told him why. "
    "He is still at the station."
)


def chunks_for(stage: str) -> list[Any]:
    chunks = list(read_corpus().chunks.values())
    return chunks if stage == "expand" else [c for c in chunks if c.article in SMALL_ARTICLES]


def questions_for(stage: str) -> list[dict[str, Any]]:
    qs = [q for q in read_questions() if q["kind"] != "adversarial" or q["id"] in ANSWER_QUESTIONS]
    return qs if stage == "expand" else [q for q in qs if q["id"] in SMALL_QUESTIONS]


def plan(stage: str) -> dict[str, Any]:
    chunks, questions = chunks_for(stage), questions_for(stage)
    return {
        "stage": stage,
        "document_embedding_texts": len(chunks),
        "document_embedding_tokens_est": sum(c.token_count for c in chunks),
        "query_embedding_texts": len(questions),
        "generation_calls_max": 2 * len(ANSWER_QUESTIONS) + 2,  # +1 condense-free; retries bounded
        "scenario_runs": 1,
        "store": str(STORE.relative_to(ROOT)),
    }


class Live:
    """One isolated live run: its settings, providers, store and report."""

    def __init__(self, stage: str) -> None:
        self.stage = stage
        self.settings = get_settings().model_copy(
            update={
                "vector_collection": "eval-authoritative",
                "vector_user_collection": "eval-user",
                "gemini_timeout_seconds": 30,  # the spec maximum (REQ-GEN-005)
            }
        )
        # Counted against the shared daily ceilings (REQ-COST-003).
        self.client = GeminiClient(
            self.settings, DailyQuota(RedisClient(self.settings), self.settings)
        )
        self.store = ChromaStore(
            self.settings,
            chromadb.PersistentClient(
                path=str(STORE), settings=ChromaSettings(anonymized_telemetry=False)
            ),
        )
        self.corpus = read_corpus()
        self.source = uuid.uuid4()
        self.articles = frozenset(c.article for c in self.corpus.chunks.values() if c.article)
        self.report: dict[str, Any] = {"plan": plan(stage), "usage": [], "errors": []}

    def note(self, kind: str, usage: Usage) -> None:
        self.report["usage"].append(
            {
                "kind": kind,
                "model": usage.model,
                "tokens_in": usage.tokens_in,
                "tokens_out": usage.tokens_out,
                "thought_tokens": usage.thought_tokens,
                "latency_ms": usage.latency_ms,
            }
        )

    async def index(self) -> set[str]:
        chunks = chunks_for(self.stage)
        started = time.perf_counter()
        for i in range(0, len(chunks), 50):
            batch = chunks[i : i + 50]
            vectors, usage = await self.client.embed(
                [c.text for c in batch], kind="document", titles=[c.title for c in batch]
            )
            self.note("document_embedding", usage)
            await self.store.upsert(
                [
                    Vector(c.chunk_id, v, {"article": c.article or "", "page": c.page or 0})
                    for c, v in zip(batch, vectors, strict=True)
                ],
                namespace=self.settings.vector_collection,
            )
        self.report["indexing_ms"] = int((time.perf_counter() - started) * 1000)
        return {c.article for c in chunks}

    async def retrieve(self, indexed: set[str]) -> float:
        questions = questions_for(self.stage)
        vectors, usage = await self.client.embed([q["question"] for q in questions], kind="query")
        self.note("query_embedding", usage)
        positives: list[float] = []
        negatives: list[float] = []
        rows = []
        for q, v in zip(questions, vectors, strict=True):
            matches = await self.store.query(
                v, namespace=self.settings.vector_collection, top_k=self.settings.retrieval_top_k
            )
            top = max((m.score for m in matches), default=0.0)
            expected = set(q["expected_articles"]) & indexed
            article = {m.id: self.corpus.chunks[m.id].article for m in matches}
            best = max((m.score for m in matches if article[m.id] in expected), default=0.0)
            if q["kind"] == "answerable" and expected:
                positives.append(best)
            elif q["kind"] == "unanswerable":
                negatives.append(top)
            rows.append(
                {
                    "id": q["id"],
                    "kind": q["kind"],
                    "top_similarity": round(top, 4),
                    "expected_best": round(best, 4),
                    "top_article": article[matches[0].id] if matches else None,
                }
            )
        self.report["retrieval"] = rows
        self.report["calibration"] = best_threshold(positives, negatives)
        self.report["calibration_size"] = {
            "answerable": len(positives),
            "unanswerable": len(negatives),
        }
        threshold: float = self.report["calibration"]["threshold"]
        return threshold

    def facts(self) -> Facts:
        return Facts(frozenset({self.source}), self.articles, frozenset())

    async def answer(self, threshold: float) -> None:
        async def none(_: Any) -> list[Any]:
            return []

        s = self.settings
        deps = ai_teacher.Deps(
            provider=self.client,
            store=self.store,
            corpus=self.corpus,
            authoritative_namespace=s.vector_collection,
            user_namespace=s.vector_user_collection,
            top_k=s.retrieval_top_k,
            min_score=threshold,
            budget=s.rag_context_token_budget,
            verified_articles=self.articles,
            facts=self.facts(),
            source_id=self.source,
            user_chunks=none,
            document_chunks=none,
        )
        by_id = {q["id"]: q for q in read_questions()}
        answers = []
        for qid in ANSWER_QUESTIONS:
            t0 = time.perf_counter()
            result = await ai_teacher.run(
                deps,
                user_id="live-check",
                message=by_id[qid]["question"],
                history=[],
                document_ids=[],
                deadline_seconds=s.ai_graph_deadline_seconds,
            )
            for u in result.usage:
                self.note(f"answer:{qid}", u)
            answers.append(
                {
                    "id": qid,
                    "outcome": result.outcome,
                    "cited_articles": sorted({c["article"] for c in result.citations}),
                    "failures": result.failures[:3],
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                    "answer_preview": result.answer.answer[:240] if result.answer else None,
                }
            )
        self.report["answers"] = answers

    async def scenario(self, threshold: float) -> None:
        s = self.settings
        rules = [
            Rule(
                "r-grounds",
                "Ask to be told the grounds of arrest",
                "permitted",
                "Article 22(1).",
                None,
                all=(Predicate("arrested", "eq", True),),
                required_facts=(RequiredFact("arrested", "Was the person arrested?"),),
            )
        ]
        deps = scenario.ScenarioDeps(
            provider=self.client,
            store=self.store,
            corpus=self.corpus,
            namespace=s.vector_collection,
            top_k=s.retrieval_top_k,
            min_score=threshold,
            budget=s.rag_context_token_budget,
            verified_articles=self.articles,
            facts=self.facts(),
            source_id=self.source,
            rules=rules,
            fact_questions={
                "arrested": "Was the person arrested?",
                "told_grounds": "Was the person told why?",
            },
            today=date.today(),
        )
        t0 = time.perf_counter()
        out = await scenario.run(deps, SITUATION, deadline_seconds=s.ai_graph_deadline_seconds)
        for u in out.usage:
            self.note("scenario", u)
        self.report["scenario"] = {
            "emergency": out.emergency,
            "options": [(o["title"], o["status"]) for o in out.result.get("options", [])],
            "facts": [(f["key"], f["state"]) for f in out.result.get("facts", [])],
            "provisions": [p["article"] for p in out.result.get("applicable_provisions", [])],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }


async def run(stage: str) -> int:
    live = Live(stage)
    try:
        threshold = await live.retrieve(await live.index())
        await live.answer(threshold)
        await live.scenario(threshold)
    except AiError as error:
        live.report["errors"].append(
            f"stopped: {error} (no retry; free-tier quota may be exhausted)"
        )
    out = ROOT / "tests" / "eval" / f"live-{stage}-{live.settings.embedding_model}.json"
    text = json.dumps(live.report, indent=2, ensure_ascii=False) + "\n"
    out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 1 if live.report["errors"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--stage", choices=["small", "expand"], default="small")
    args = parser.parse_args()
    if args.plan:
        sys.stdout.write(json.dumps(plan(args.stage), indent=2) + "\n")
        raise SystemExit(0)
    raise SystemExit(asyncio.run(run(args.stage)))
