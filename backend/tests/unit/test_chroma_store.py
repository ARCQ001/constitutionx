"""ChromaStore against a real Chroma engine (on-disk, temporary) — ADR 0017, REQ-RAG-002,
REQ-AIT-004.

No network and no Gemini: vectors are deterministic 768-dimension text hashes
(:func:`hash_embedding`), so similarity is meaningful but provider-free. This verifies Chroma
itself — collection stamping, the cosine distance → similarity conversion, filters, deletion,
persistence across a restart and idempotent upserts — not live answer quality.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
from pathlib import Path
from typing import Any

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app.ai.client import AiUnavailable
from app.ai.retrieval import ChromaStore, Vector, user_filter
from app.core.config import Settings
from tests.unit.test_config import _base_kwargs

DIM = 768


def hash_embedding(text: str, dim: int = DIM) -> list[float]:
    """A unit vector from word hashes: texts sharing words point in similar directions."""
    vector = [0.0] * dim
    for word in text.casefold().split():
        h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big")
        vector[h % dim] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


#: Hash vectors carry their own model name, so their collections are named and stamped apart
#: from real Gemini collections and the store refuses to mix the two (ADR 0017).
HASH_MODEL = "test-word-hash"


def settings() -> Settings:
    return Settings(**{**_base_kwargs(), "embedding_dim": DIM, "embedding_model": HASH_MODEL})  # type: ignore[arg-type]


def client(path: Path) -> Any:
    return chromadb.PersistentClient(
        path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
    )


def run(coro: Any) -> Any:
    return asyncio.run(coro)


USER = "constitutionx-user-documents"
AUTH = "constitutionx-authoritative"


def vec(i: str, text: str, **meta: Any) -> Vector:
    return Vector(i, hash_embedding(text), meta)


def test_similarity_is_one_minus_cosine_distance_and_ordered(tmp_path: Path) -> None:
    store = ChromaStore(settings(), client(tmp_path))
    run(
        store.upsert(
            [vec("a", "equality before law"), vec("b", "abolition of titles")], namespace=AUTH
        )
    )

    matches = run(store.query(hash_embedding("equality before law"), namespace=AUTH, top_k=2))

    assert [m.id for m in matches] == ["a", "b"]
    assert matches[0].score == pytest.approx(1.0, abs=1e-5)
    assert matches[1].score < 0.2


def test_collections_are_stamped_and_another_space_is_refused(tmp_path: Path) -> None:
    c = client(tmp_path)
    s = settings()
    c.get_or_create_collection(
        s.collection_name(AUTH),
        embedding_function=None,
        configuration={"hnsw": {"space": "l2"}},
        metadata={"embedding_model": "some-other-model", "embedding_dim": DIM, "metric": "l2"},
    )
    with pytest.raises(AiUnavailable):
        run(ChromaStore(s, c).query(hash_embedding("x"), namespace=AUTH, top_k=1))
    assert s.collection_name(AUTH) == f"{AUTH}-{HASH_MODEL}-{DIM}"


def test_a_wrong_dimension_is_never_written(tmp_path: Path) -> None:
    store = ChromaStore(settings(), client(tmp_path))
    with pytest.raises(AiUnavailable):
        run(store.upsert([Vector("x", [0.1] * 4, {})], namespace=AUTH))


def test_a_user_filter_never_returns_another_users_chunks(tmp_path: Path) -> None:
    store = ChromaStore(settings(), client(tmp_path))
    run(
        store.upsert(
            [
                vec("a1", "my private notes on liberty", user_id="user-a", document_id="d-a"),
                vec("b1", "my private notes on liberty", user_id="user-b", document_id="d-b"),
            ],
            namespace=USER,
        )
    )
    flt = user_filter("user-b", None)
    matches = run(
        store.query(hash_embedding("notes on liberty"), namespace=USER, top_k=10, filter=flt)
    )
    assert [m.id for m in matches] == ["b1"]
    with pytest.raises(ValueError):
        user_filter("", None)  # no user, no query


def test_delete_by_id_and_by_document_filter(tmp_path: Path) -> None:
    store = ChromaStore(settings(), client(tmp_path))
    run(
        store.upsert(
            [vec(f"c{i}", f"chunk {i}", user_id="u", document_id="doc-1") for i in range(3)]
            + [vec("keep", "other", user_id="u", document_id="doc-2")],
            namespace=USER,
        )
    )
    run(store.delete(["c0"], namespace=USER))
    run(store.delete_where({"document_id": {"$eq": "doc-1"}}, namespace=USER))  # leftovers too
    left = run(store.query(hash_embedding("chunk other"), namespace=USER, top_k=10))
    assert [m.id for m in left] == ["keep"]
    with pytest.raises(ValueError):
        run(store.delete_where({}, namespace=USER))  # never "delete everything"


def test_vectors_survive_a_restart_and_upserts_are_idempotent(tmp_path: Path) -> None:
    first = ChromaStore(settings(), client(tmp_path))
    batch = [vec("p1", "article twenty one life"), vec("p2", "article fourteen equality")]
    run(first.upsert(batch, namespace=AUTH))
    run(first.upsert(batch, namespace=AUTH))  # a retried job writes the same ids
    del first

    reopened = ChromaStore(settings(), client(tmp_path))  # a new process, same store
    matches = run(reopened.query(hash_embedding("life"), namespace=AUTH, top_k=10))
    assert sorted(m.id for m in matches) == ["p1", "p2"]
    assert run(reopened.dimension()) == DIM


def test_hash_vectors_can_never_enter_a_real_gemini_collection(tmp_path: Path) -> None:
    c = client(tmp_path)
    real = settings().model_copy(update={"embedding_model": "gemini-embedding-2"})
    ChromaStore(real, c)._collection(AUTH)  # a real collection exists in the same store
    hashed = ChromaStore(settings(), c)
    run(hashed.upsert([vec("h1", "hash vector")], namespace=AUTH))
    names = {col.name for col in c.list_collections()}
    assert names == {f"{AUTH}-gemini-embedding-2-{DIM}", f"{AUTH}-{HASH_MODEL}-{DIM}"}
    assert c.get_collection(f"{AUTH}-gemini-embedding-2-{DIM}").count() == 0
