"""The retrieval chunk file and its indexing — §13 (REQ-ING-003/006), REQ-COST-006.

Part V Articles 52, 53 and 74–78 join retrieval under the owner's authorization of 1 Nov 2026:
the Part III chunks (and so their ids and vectors) are unchanged, a Part V text must equal its
approved record, and a repeated upsert embeds only what the collection lacks.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app.ai.retrieval import ChromaStore, Vector
from scripts import index_part_iii as index
from scripts.constitution.load import read_corpus
from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.chunks import CHUNKS_NAME, build_chunks
from scripts.part_iii.source import PROCESSED_DIR
from tests.unit.test_chroma_store import client, hash_embedding, run, settings


def test_part_iii_chunks_and_ids_are_unchanged_by_part_v() -> None:
    part_iii_only = build_chunks(read_artifact())
    combined = index.indexed_chunks()

    assert combined[: len(part_iii_only)] == part_iii_only
    with_part_v = build_chunks(read_artifact(), index.part_v_articles())
    assert combined[: len(with_part_v)] == with_part_v


def test_part_v_chunks_carry_their_part_chapter_and_path() -> None:
    part_iii_count = len(build_chunks(read_artifact()))
    part_v = build_chunks(read_artifact(), index.part_v_articles())[part_iii_count:]

    assert sorted({c.article for c in part_v}, key=int) == list(index.PART_V_INDEXED)
    assert {c.chapter for c in part_v} == {"I"}
    assert all(c.structural_path == f"Part V/Article {c.article}" for c in part_v)
    part_iii_ids = {c.chunk_id for c in build_chunks(read_artifact())}
    assert not part_iii_ids & {c.chunk_id for c in part_v}


def test_cited_articles_are_indexed_under_their_own_part() -> None:
    from scripts.constitution.load import read_corpus

    parts = {r["number"]: r.get("part") for r in read_corpus().records if r["kind"] == "article"}
    known = {c.chunk_id for c in build_chunks(read_artifact(), index.part_v_articles())}
    cited = [c for c in index.indexed_chunks() if c.chunk_id not in known]

    assert {c.article for c in cited} == set(index.CITED_INDEXED)
    assert all(c.part == parts[c.article] for c in cited)
    assert all(c.structural_path == f"Part {c.part}/Article {c.article}" for c in cited)


def test_the_committed_chunk_file_holds_exactly_these_chunks() -> None:
    lines = (PROCESSED_DIR / CHUNKS_NAME).read_text(encoding="utf-8").splitlines()

    assert [json.loads(line)["chunk_id"] for line in lines] == [
        c.chunk_id for c in index.indexed_chunks()
    ]


def test_a_part_v_text_unlike_its_approved_record_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = read_corpus()

    class Altered:
        records = [
            {**r, "text_sha256": "0" * 64} if r["key"] == "article:74" else r for r in real.records
        ]

    monkeypatch.setattr(index, "read_corpus", lambda: Altered)

    with pytest.raises(ArtifactError, match="Article 74"):
        index.part_v_articles()


def test_only_missing_or_changed_chunks_are_embedded_again() -> None:
    chunks = index.indexed_chunks()[:3]
    first, second, third = chunks
    stored: dict[str, dict[str, object]] = {
        first.chunk_id: {"text_sha256": index.text_sha256(first), "source_id": "src"},
        second.chunk_id: {"text_sha256": "stale", "source_id": "src"},
    }

    assert index.pending(chunks, stored, "src") == [second, third]
    assert index.pending(chunks, stored, "another source") == chunks
    edited = dataclasses.replace(first, text=first.text + " ")
    assert index.pending([edited], stored, "src") == [edited]


def test_the_store_reads_back_the_metadata_it_holds(tmp_path: Path) -> None:
    store = ChromaStore(settings(), client(tmp_path))
    meta: dict[str, Any] = {"chunk_id": "a", "text_sha256": "abc", "source_id": "src"}
    run(store.upsert([Vector("a", hash_embedding("a"), meta)], namespace="authoritative"))

    held = run(store.stored_metadata(["a", "missing"], namespace="authoritative"))

    assert held == {"a": meta}
    assert run(store.stored_metadata([], namespace="authoritative")) == {}
