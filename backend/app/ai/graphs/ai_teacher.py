"""The AI Teacher RAG workflow as a bounded LangGraph graph — §14–§16, §33 (v3.5), ADR 0016.

```
condense ─▶ select ─▶ retrieve ─▶ sufficiency ─┬─▶ generate ─▶ validate ─┬─▶ finalize
   │                     ▲             │       │       ▲                 │
   └─clarify─▶ END       └─ widen once ┘       │       └─ stricter once ─┘
                                               └─ insufficient ─▶ END (no model call)
```

- **condense** (fast model, only when there is history): the follow-up as a standalone question,
  or a clarifying question that ends the run with no constitutional claim.
- **select**: which corpora — the authoritative namespace, the caller's chosen documents, or
  both (an Article named in a document question also searches the Constitution).
- **retrieve**: one query embedding; the authoritative query is filtered on a named Article
  (REQ-RAG-004); the user-document query is always filtered on the caller (REQ-AIT-004). A
  summary of a document takes its chunks in page order instead of a similarity search.
- **sufficiency**: threshold, dedupe, per-path cap and token budget (REQ-RAG-003); only chunks
  resolved from trusted sources survive (verified Articles from the committed corpus; the
  caller's own document chunks). Nothing left: widen once (drop the Article filter), then
  ``insufficient_evidence`` — the generation model is not called (REQ-RAG-005).
- **generate**: one structured call; invalid JSON gets one repair call, then ``failed``.
- **validate**: §16.2 on authoritative claims, §16.3 on document claims; a failure gets one
  stricter regeneration, then ``AI_CITATION_VALIDATION_FAILED`` (REQ-CIT-002 step 8).

Bounds: at most one widening, one schema repair and one citation retry; recursion limit 12;
each provider call has its own timeout and the whole run a deadline (:func:`run`).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai import citation
from app.ai.client import AiOutputInvalid, AiProvider, Usage
from app.ai.corpus import Corpus
from app.ai.prompts import ai_teacher as prompts
from app.ai.retrieval import Match, VectorStore, select_matches, user_filter
from app.ai.schemas.ai_teacher import Condensed, ModelAnswer

Outcome = Literal["answered", "insufficient_evidence", "clarification", "failed"]
RECURSION_LIMIT = 12
_SUMMARY_WORDS = ("summar", "saransh", "सारांश", "overview", "key points", "main points")


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    document_id: str
    filename: str
    page_from: int
    page_to: int
    text: str
    token_count: int


@dataclass(frozen=True)
class Deps:
    """Everything the graph touches, injected (tests pass fakes)."""

    provider: AiProvider
    store: VectorStore
    corpus: Corpus
    authoritative_namespace: str
    user_namespace: str
    top_k: int
    min_score: float
    budget: int
    #: Article numbers whose database row is verified now; others never ground an answer.
    verified_articles: frozenset[str]
    #: §16.2 step 3 / 4 / 6 facts.
    facts: citation.Facts
    #: The authoritative source row id, for citations.
    source_id: uuid.UUID
    #: The caller's own chunks for these ids (others are silently absent).
    user_chunks: Callable[[Sequence[str]], Awaitable[list[DocumentChunk]]]
    #: The caller's chosen documents' chunks in page order (for summaries).
    document_chunks: Callable[[Sequence[str]], Awaitable[list[DocumentChunk]]]


class State(TypedDict, total=False):
    user_id: str
    message: str
    history: list[tuple[str, str]]
    document_ids: list[str]
    question: str
    language: str
    articles: list[str]
    use_constitution: bool
    use_documents: bool
    summary: bool
    widened: bool
    matches_auth: list[Match]
    matches_docs: list[Match]
    doc_chunks: dict[str, DocumentChunk]
    context: list[prompts.ContextChunk]
    answer: ModelAnswer | None
    attempts: int
    stricter: bool
    failures: list[str]
    outcome: Outcome
    clarifying_question: str | None
    usage: list[Usage]
    embedding_calls: int
    embedding_ms: int
    vector_ms: int


@dataclass
class Result:
    outcome: Outcome
    answer: ModelAnswer | None
    context: list[prompts.ContextChunk]
    citations: list[dict[str, Any]]
    document_citations: list[dict[str, Any]]
    clarifying_question: str | None
    usage: list[Usage] = field(default_factory=list)
    embedding_calls: int = 0
    #: Stage timings for latency evidence: provider embedding, and Chroma search + ownership.
    embedding_ms: int = 0
    vector_ms: int = 0
    failures: list[str] = field(default_factory=list)
    retrieved_ids: list[str] = field(default_factory=list)


class _Graph:
    """The node functions over ``deps``; each node is its own method."""

    def __init__(self, deps: Deps) -> None:
        self.deps = deps

    async def condense(self, state: State) -> State:
        message = state["message"]
        history = state.get("history") or []
        usage = list(state.get("usage") or [])
        language = "hi" if any("ऀ" <= ch <= "ॿ" for ch in message) else "en"
        if not history:
            return {"question": message, "language": language, "usage": usage}
        out = await self.deps.provider.generate_json(
            system=prompts.CONDENSE,
            content=prompts.condense_content(history[-6:], message),
            schema=Condensed,
            fast=True,
        )
        usage.append(out.usage)
        if out.value.needs_clarification:
            return {
                "outcome": "clarification",
                "clarifying_question": out.value.clarifying_question,
                "usage": usage,
            }
        return {
            "question": out.value.standalone_question,
            "language": out.value.language,
            "usage": usage,
        }

    @staticmethod
    def after_condense(state: State) -> str:
        return END if state.get("outcome") == "clarification" else "select"

    async def select(self, state: State) -> State:
        question = state["question"]
        articles = sorted(citation.articles_in(question))
        documents = bool(state.get("document_ids"))
        summary = documents and any(w in question.casefold() for w in _SUMMARY_WORDS)
        return {
            "articles": articles,
            "use_documents": documents,
            "use_constitution": not documents or bool(articles),
            "summary": summary,
        }

    async def retrieve(self, state: State) -> State:
        update: State = {"matches_auth": [], "matches_docs": [], "doc_chunks": {}}
        calls = state.get("embedding_calls", 0)
        if state.get("summary"):
            chunks = await self.deps.document_chunks(state["document_ids"])
            update["doc_chunks"] = {c.chunk_id: c for c in chunks}
            update["matches_docs"] = [Match(c.chunk_id, 1.0) for c in chunks]
            if not state.get("use_constitution"):
                return update
        vectors, embed_usage = await self.deps.provider.embed([state["question"]], kind="query")
        calls += 1
        update["embedding_ms"] = state.get("embedding_ms", 0) + embed_usage.latency_ms
        searched = time.perf_counter()
        vector = vectors[0]
        if state.get("use_constitution"):
            articles = state.get("articles") or []
            flt = {"article": {"$in": articles}} if articles and not state.get("widened") else None
            update["matches_auth"] = await self.deps.store.query(
                vector,
                namespace=self.deps.authoritative_namespace,
                top_k=self.deps.top_k,
                filter=flt,
            )
        if state.get("use_documents") and not state.get("summary"):
            matches = await self.deps.store.query(
                vector,
                namespace=self.deps.user_namespace,
                top_k=self.deps.top_k,
                filter=user_filter(state["user_id"], state["document_ids"]),
            )
            owned = await self.deps.user_chunks([m.id for m in matches])
            update["doc_chunks"] = {c.chunk_id: c for c in owned}
            update["matches_docs"] = matches
        update["embedding_calls"] = calls
        update["vector_ms"] = state.get("vector_ms", 0) + int(
            (time.perf_counter() - searched) * 1000
        )
        return update

    async def sufficiency(self, state: State) -> State:
        def auth(chunk_id: str) -> tuple[str, int] | None:
            chunk = self.deps.corpus.get(chunk_id)
            if chunk is None or chunk.article not in self.deps.verified_articles:
                return None
            return chunk.structural_path, chunk.token_count

        docs = state.get("doc_chunks") or {}

        def doc(chunk_id: str) -> tuple[str, int] | None:
            chunk = docs.get(chunk_id)
            return None if chunk is None else (f"doc:{chunk.document_id}", chunk.token_count)

        summary = bool(state.get("summary"))
        doc_budget = (
            self.deps.budget if not state.get("use_constitution") else self.deps.budget // 2
        )
        chosen_docs = select_matches(
            state.get("matches_docs") or [],
            doc,
            min_score=0.0 if summary else self.deps.min_score,
            budget=doc_budget,
            per_path=64 if summary else 4,
        )
        used = sum(c.tokens for c in chosen_docs)
        chosen_auth = select_matches(
            state.get("matches_auth") or [],
            auth,
            min_score=self.deps.min_score,
            budget=self.deps.budget - used,
        )
        context = [
            prompts.ContextChunk(
                c.id,
                "authoritative",
                _auth_label(self.deps.corpus, c.id),
                self.deps.corpus.chunks[c.id].text,
            )
            for c in chosen_auth
        ] + [
            prompts.ContextChunk(c.id, "user_document", _doc_label(docs[c.id]), docs[c.id].text)
            for c in chosen_docs
        ]
        if context:
            return {"context": context}
        if state.get("articles") and not state.get("widened"):
            return {"context": [], "widened": True}
        return {"context": [], "outcome": "insufficient_evidence"}

    @staticmethod
    def after_sufficiency(state: State) -> str:
        if state.get("context"):
            return "generate"
        return END if state.get("outcome") == "insufficient_evidence" else "retrieve"

    async def generate(self, state: State) -> State:
        usage = list(state.get("usage") or [])
        system = prompts.SYSTEM + (prompts.STRICTER if state.get("stricter") else "")
        content = prompts.answer_content(
            state["context"], (state.get("history") or [])[-6:], state["question"]
        )
        for repair in (False, True):
            try:
                out = await self.deps.provider.generate_json(
                    system=system, content=content, schema=ModelAnswer
                )
            except AiOutputInvalid:
                if repair:
                    return {"outcome": "failed", "failures": ["schema"], "usage": usage}
                continue
            usage.append(out.usage)
            return {"answer": out.value, "attempts": state.get("attempts", 0) + 1, "usage": usage}
        return {"outcome": "failed", "usage": usage}  # pragma: no cover — loop always returns

    @staticmethod
    def after_generate(state: State) -> str:
        return END if state.get("outcome") == "failed" else "validate"

    async def validate(self, state: State) -> State:
        answer = state["answer"]
        assert answer is not None
        if answer.needs_clarification:
            return {"outcome": "clarification", "clarifying_question": answer.clarifying_question}
        if answer.insufficient_evidence:
            return {"outcome": "insufficient_evidence"}
        failures = _citation_failures(answer, state["context"], self.deps)
        if not failures:
            return {"outcome": "answered", "failures": []}
        if state.get("attempts", 0) < 2:
            return {"stricter": True, "failures": failures}
        return {"outcome": "failed", "failures": failures}

    @staticmethod
    def after_validate(state: State) -> str:
        if state.get("outcome") in ("answered", "clarification", "insufficient_evidence", "failed"):
            return END
        return "generate"

    def compile(self) -> Any:
        graph = StateGraph(State)
        graph.add_node("condense", self.condense)
        graph.add_node("select", self.select)
        graph.add_node("retrieve", self.retrieve)
        graph.add_node("sufficiency", self.sufficiency)
        graph.add_node("generate", self.generate)
        graph.add_node("validate", self.validate)
        graph.add_edge(START, "condense")
        graph.add_conditional_edges("condense", self.after_condense, ["select", END])
        graph.add_edge("select", "retrieve")
        graph.add_edge("retrieve", "sufficiency")
        graph.add_conditional_edges(
            "sufficiency", self.after_sufficiency, ["generate", "retrieve", END]
        )
        graph.add_conditional_edges("generate", self.after_generate, ["validate", END])
        graph.add_conditional_edges("validate", self.after_validate, ["generate", END])
        return graph.compile()


def build(deps: Deps) -> Any:
    """The compiled graph over ``deps``."""
    return _Graph(deps).compile()


def _auth_label(corpus: Corpus, chunk_id: str) -> str:
    chunk = corpus.chunks[chunk_id]
    return f"Article {chunk.article}, p. {chunk.page}" if chunk.article else chunk.title


def _doc_label(chunk: DocumentChunk) -> str:
    """The prompt's label for a user source: pages only, never the filename (ADR 0016)."""
    pages = (
        f"p. {chunk.page_from}"
        if chunk.page_from == chunk.page_to
        else f"pp. {chunk.page_from}–{chunk.page_to}"
    )
    return f"your document, {pages}"


def _citation_failures(
    answer: ModelAnswer, context: Sequence[prompts.ContextChunk], deps: Deps
) -> list[str]:
    """§16.2 on authoritative claims; §16.3 on document claims (ADR 0016 C8).

    Steps 1–2 for every claim. Steps 3–7 (sources, Articles, cases, video) for claims citing
    authoritative chunks. Article numbers in the answer text must be in the authoritative
    context, or named by a chosen user-document chunk (the answer then reports what the
    document says; it is never validated as law).
    """
    kinds = {c.chunk_id: c.kind for c in context}
    if not answer.claims:
        return ["an answer with no cited claim"]
    failures: list[str] = []
    auth_claims: list[citation.Claim] = []
    for claim in answer.claims:
        if not claim.chunk_ids:
            failures.append(citation.Failure.CLAIM_WITHOUT_CHUNK.value)
            continue
        unknown = [i for i in claim.chunk_ids if i not in kinds]
        if unknown:
            failures.append(f"{citation.Failure.CHUNK_NOT_RETRIEVED.value}:{unknown[0]}")
            continue
        ids = [i for i in claim.chunk_ids if kinds[i] == "authoritative"]
        if ids:
            auth_claims.append(citation.Claim(claim.text, ids))
    retrieved = {
        c.chunk_id: citation.RetrievedChunk(
            c.chunk_id, deps.source_id, article=deps.corpus.chunks[c.chunk_id].article
        )
        for c in context
        if c.kind == "authoritative"
    }
    verdict = citation.validate("", auth_claims, retrieved, deps.facts)
    failures += [f"{kind.value}:{detail}" for kind, detail in verdict.failures]
    in_context = {r.article for r in retrieved.values() if r.article}
    in_documents = set().union(
        *(citation.articles_in(c.text) for c in context if c.kind == "user_document")
    )
    for article in sorted(citation.articles_in(answer.answer)):
        if article in in_context or article in in_documents:
            continue
        failures.append(f"{citation.Failure.ARTICLE_NOT_IN_CONTEXT.value}:{article}")
    for case in sorted(citation.cases_in(answer.answer)):
        if not any(citation.case_known(case, name) for name in deps.facts.cases) and not any(
            case[0] in c.text for c in context if c.kind == "user_document"
        ):
            failures.append(f"{citation.Failure.UNKNOWN_CASE.value}:{case[0]} v. {case[1]}")
    return failures


def safe_follow_ups(
    answer: ModelAnswer, context: Sequence[prompts.ContextChunk], corpus: Corpus
) -> list[str]:
    """Suggested questions that name no Article outside the context (REQ-GEN-006)."""
    allowed = {corpus.chunks[c.chunk_id].article for c in context if c.kind == "authoritative"}
    return [q for q in answer.follow_up_questions if citation.articles_in(q) <= allowed][:3]


def citations_for(
    result_context: Sequence[prompts.ContextChunk],
    answer: ModelAnswer,
    deps: Deps,
    docs: dict[str, DocumentChunk],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Citations built from trusted rows for every chunk the answer's claims cite."""
    cited = [i for claim in answer.claims for i in claim.chunk_ids]
    kinds = {c.chunk_id: c.kind for c in result_context}
    auth: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    for chunk_id in dict.fromkeys(cited):
        if kinds.get(chunk_id) == "authoritative":
            chunk = deps.corpus.chunks[chunk_id]
            auth.append(
                {
                    "citation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id)),
                    "chunk_id": chunk_id,
                    "source_id": str(deps.source_id),
                    "document": chunk.document,
                    "authority": chunk.authority,
                    "version": chunk.version,
                    "article": chunk.article,
                    "part": chunk.part,
                    "clause": chunk.clause,
                    "page": chunk.page,
                    "media_id": None,
                    "start_seconds": None,
                    "effective_date": chunk.effective_date,
                }
            )
        elif kinds.get(chunk_id) == "user_document" and chunk_id in docs:
            d = docs[chunk_id]
            documents.append(
                {
                    "citation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id)),
                    "source_kind": "user_document",
                    "document_id": d.document_id,
                    "filename": d.filename,
                    "chunk_id": chunk_id,
                    "page_from": d.page_from,
                    "page_to": d.page_to,
                }
            )
    return auth, documents


async def run(
    deps: Deps,
    *,
    user_id: str,
    message: str,
    history: list[tuple[str, str]],
    document_ids: list[str],
    deadline_seconds: float,
) -> Result:
    """Run the graph once, under the whole-run deadline (raises ``TimeoutError``)."""
    app = build(deps)
    state: State = await asyncio.wait_for(
        app.ainvoke(
            {
                "user_id": user_id,
                "message": message,
                "history": history,
                "document_ids": document_ids,
            },
            config={"recursion_limit": RECURSION_LIMIT},
        ),
        timeout=deadline_seconds,
    )
    outcome: Outcome = state.get("outcome", "failed")
    answer = state.get("answer")
    context = state.get("context") or []
    auth: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    if outcome == "answered" and answer is not None:
        auth, documents = citations_for(context, answer, deps, state.get("doc_chunks") or {})
    return Result(
        outcome=outcome,
        answer=answer if outcome in ("answered", "insufficient_evidence") else None,
        context=context,
        citations=auth,
        document_citations=documents,
        clarifying_question=state.get("clarifying_question"),
        usage=state.get("usage") or [],
        embedding_calls=state.get("embedding_calls", 0),
        embedding_ms=state.get("embedding_ms", 0),
        vector_ms=state.get("vector_ms", 0),
        failures=state.get("failures") or [],
        retrieved_ids=[c.chunk_id for c in context],
    )
