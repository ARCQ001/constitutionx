"""The only place the vector store is called — REQ-RAG-001–008, REQ-AIT-004; ADR 0016, 0017.

:class:`VectorStore` is the narrow interface the graphs and the worker use (query, upsert,
delete by id or filter, dimension); :class:`ChromaStore` implements it over Chroma (owner
technology decision, ADR 0017): a local Chroma server (no account) or Chroma Cloud.

Each logical store ("namespace" below) is one Chroma collection named
``<prefix>-<embedding model>-<dimension>``, created with **no embedding function** (vectors
always come from the configured Gemini model, never Chroma's default) and the cosine space,
and stamped with the model, dimension and metric. A collection whose stamp differs from the
configuration is refused, so incompatible embeddings are never mixed (REQ-RAG-002). Chroma
returns cosine *distance*; :class:`Match` carries cosine *similarity* (``1 - distance``).

A user-document query is **always** filtered on ``user_id`` (and ``document_id`` when the
user chose documents). A match is an id and a score only: callers resolve text and metadata
from sources they own — the committed authoritative corpus, or the caller's own
``user_document_chunk`` rows — never from vector metadata, so a stale or tampered vector
cannot inject text or claim another owner (REQ-AIT-004). Filters are never the only check.

:func:`select_matches` applies REQ-RAG-003: the score threshold, de-duplication, at most
``per_path`` chunks from one structural path, and the token budget.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.ai.client import AiTimeout, AiUnavailable
from app.core.config import Settings


@dataclass(frozen=True)
class Match:
    id: str
    score: float


@dataclass(frozen=True)
class Vector:
    id: str
    values: list[float]
    metadata: dict[str, Any]


class VectorStore(Protocol):
    async def query(
        self,
        vector: list[float],
        *,
        namespace: str,
        top_k: int,
        filter: Mapping[str, Any] | None = None,
    ) -> list[Match]: ...

    async def upsert(self, vectors: Sequence[Vector], *, namespace: str) -> None: ...

    async def delete(self, ids: Sequence[str], *, namespace: str) -> None: ...

    async def delete_where(self, filter: Mapping[str, Any], *, namespace: str) -> None: ...

    async def dimension(self) -> int: ...


def user_filter(user_id: str, document_ids: Sequence[str] | None) -> dict[str, Any]:
    """The mandatory user-document filter (REQ-AIT-004)."""
    if not user_id:
        raise ValueError("a user-document query needs a user id")
    clause: dict[str, Any] = {"user_id": {"$eq": user_id}}
    if document_ids:
        clause = {"$and": [clause, {"document_id": {"$in": list(document_ids)}}]}
    return clause


class ChromaStore:
    """:class:`VectorStore` over Chroma — local server or Chroma Cloud (ADR 0017)."""

    METRIC = "cosine"

    def __init__(self, settings: Settings, client: Any = None) -> None:
        self._settings = settings
        self._timeout = float(settings.gemini_timeout_seconds)
        self._client = client
        self._collections: dict[str, Any] = {}

    def _connect(self) -> Any:
        if self._client is not None:
            return self._client
        s = self._settings
        quiet = ChromaSettings(anonymized_telemetry=False)
        if s.chroma_mode == "cloud":
            if not (s.chroma_api_key and s.chroma_tenant and s.chroma_database):
                raise AiUnavailable("Chroma Cloud is not configured")
            self._client = chromadb.CloudClient(
                tenant=s.chroma_tenant,
                database=s.chroma_database,
                api_key=s.chroma_api_key.get_secret_value(),
                settings=quiet,
            )
        else:
            self._client = chromadb.HttpClient(
                host=s.chroma_host, port=s.chroma_port, settings=quiet
            )
        return self._client

    def _collection(self, namespace: str) -> Any:
        name = self._settings.collection_name(namespace)
        if name in self._collections:
            return self._collections[name]
        stamp = {
            "embedding_model": self._settings.embedding_model,
            "embedding_dim": self._settings.embedding_dim,
            "metric": self.METRIC,
        }
        collection = self._connect().get_or_create_collection(
            name,
            embedding_function=None,
            configuration={"hnsw": {"space": self.METRIC}},
            metadata=stamp,
        )
        found = {k: (collection.metadata or {}).get(k) for k in stamp}
        space = (collection.configuration or {}).get("hnsw", {}).get("space")
        if found != stamp or space != self.METRIC:
            raise AiUnavailable(f"collection {name} has another embedding space")  # REQ-RAG-002
        self._collections[name] = collection
        return collection

    async def _run(self, work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.wait_for(asyncio.to_thread(work), timeout=self._timeout)
        except TimeoutError:
            raise AiTimeout("the vector store timed out") from None
        except AiUnavailable:
            raise
        except Exception as error:  # noqa: BLE001 — reduced to a safe category
            raise AiUnavailable(f"the vector store failed ({type(error).__name__})") from None

    async def dimension(self) -> int:
        """The configured dimension, after confirming both collections carry it."""

        def check() -> int:
            s = self._settings
            for namespace in (s.vector_collection, s.vector_user_collection):
                self._collection(namespace)
            return s.embedding_dim

        result: int = await self._run(check)
        return result

    async def query(
        self,
        vector: list[float],
        *,
        namespace: str,
        top_k: int,
        filter: Mapping[str, Any] | None = None,
    ) -> list[Match]:
        def work() -> list[Match]:
            result = self._collection(namespace).query(
                query_embeddings=[vector],
                n_results=top_k,
                where=dict(filter) if filter else None,
                include=["distances"],
            )
            ids = (result.get("ids") or [[]])[0]
            distances = (result.get("distances") or [[]])[0]
            return [Match(str(i), 1.0 - float(d)) for i, d in zip(ids, distances, strict=True)]

        matches: list[Match] = await self._run(work)
        return matches

    async def upsert(self, vectors: Sequence[Vector], *, namespace: str) -> None:
        if not vectors:
            return
        if any(len(v.values) != self._settings.embedding_dim for v in vectors):
            raise AiUnavailable("an embedding has the wrong dimension")  # never mixed

        def work() -> None:
            self._collection(namespace).upsert(
                ids=[v.id for v in vectors],
                embeddings=[v.values for v in vectors],
                # Chroma refuses empty metadata; a vector always carries at least its id.
                metadatas=[
                    {k: x for k, x in v.metadata.items() if x is not None} or {"chunk_id": v.id}
                    for v in vectors
                ],
            )

        await self._run(work)

    async def delete(self, ids: Sequence[str], *, namespace: str) -> None:
        if not ids:
            return
        batch = list(ids)
        await self._run(lambda: self._collection(namespace).delete(ids=batch))

    async def stored_metadata(
        self, ids: Sequence[str], *, namespace: str
    ) -> dict[str, dict[str, Any]]:
        """The metadata stored for each of [ids] that is present (indexing tools)."""
        if not ids:
            return {}
        batch = list(ids)

        def work() -> dict[str, dict[str, Any]]:
            got = self._collection(namespace).get(ids=batch, include=["metadatas"])
            found = got.get("ids") or []
            metadatas = got.get("metadatas") or [None] * len(found)
            return {str(i): dict(m or {}) for i, m in zip(found, metadatas, strict=True)}

        stored: dict[str, dict[str, Any]] = await self._run(work)
        return stored

    async def delete_where(self, filter: Mapping[str, Any], *, namespace: str) -> None:
        if not filter:
            raise ValueError("a filtered delete needs a filter")  # never "delete everything"
        where = dict(filter)
        await self._run(lambda: self._collection(namespace).delete(where=where))

    async def ping(self) -> None:
        """Readiness: the store answers and both collections carry the configured space."""
        await self.dimension()


@dataclass(frozen=True)
class Selected:
    id: str
    score: float
    path: str
    tokens: int


def select_matches(
    matches: Sequence[Match],
    resolve: Callable[[str], tuple[str, int] | None],
    *,
    min_score: float,
    budget: int,
    per_path: int = 3,
) -> list[Selected]:
    """REQ-RAG-003/005: threshold, dedupe, ≤ ``per_path`` per structural path, token budget.

    ``resolve`` maps an id to ``(structural path, tokens)`` from a trusted source, or None
    when the id is unknown or not the caller's — such a match is dropped.
    """
    chosen: list[Selected] = []
    seen: set[str] = set()
    per: dict[str, int] = {}
    used = 0
    for match in sorted(matches, key=lambda m: -m.score):
        if match.score < min_score or match.id in seen:
            continue
        resolved = resolve(match.id)
        if resolved is None:
            continue
        path, size = resolved
        if per.get(path, 0) >= per_path or used + size > budget:
            continue
        seen.add(match.id)
        per[path] = per.get(path, 0) + 1
        used += size
        chosen.append(Selected(match.id, match.score, path, size))
    return chosen
