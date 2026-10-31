"""The authoritative corpus, read from the committed chunk file — REQ-ING-006/007, ADR 0016.

``backend/data/processed/canonical-constitution_chunks.jsonl`` is produced by
``scripts/index_part_iii.py`` from the reviewed Part III extraction. The application never
writes it; it reads it once, checks its SHA-256 against ``manifest.json`` (a mismatch refuses
the corpus), and resolves every retrieved chunk id to its text and metadata here. Vector
metadata is never trusted for text (``retrieval``).

Only Articles whose database row is ``verified`` may ground an answer; the graph checks that
per request, so a withdrawn Article stops grounding answers without re-indexing.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
CHUNKS_PATH = PROCESSED / "canonical-constitution_chunks.jsonl"
MANIFEST_PATH = PROCESSED / "manifest.json"
MANIFEST_KEY = "canonical_chunks"


class CorpusError(Exception):
    """The committed corpus is missing or does not match its manifest."""


@dataclass(frozen=True)
class CorpusChunk:
    chunk_id: str
    document: str
    authority: str
    version: str
    effective_date: str | None
    part: str | None
    article: str | None
    clause: str | None
    page: int | None
    structural_path: str
    token_count: int
    title: str
    text: str


@dataclass(frozen=True)
class Corpus:
    chunks: dict[str, CorpusChunk]
    sha256: str

    def get(self, chunk_id: str) -> CorpusChunk | None:
        return self.chunks.get(chunk_id)

    def for_article(self, number: str) -> list[CorpusChunk]:
        return [c for c in self.chunks.values() if c.article == number]


def read_corpus(chunks_path: Path = CHUNKS_PATH, manifest_path: Path = MANIFEST_PATH) -> Corpus:
    try:
        raw = chunks_path.read_bytes()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CorpusError("the authoritative corpus or its manifest cannot be read") from None
    digest = hashlib.sha256(raw).hexdigest()
    expected = (manifest.get(MANIFEST_KEY) or {}).get("sha256")
    if digest != expected:
        raise CorpusError("the authoritative corpus does not match its manifest")
    chunks: dict[str, CorpusChunk] = {}
    for line in raw.decode("utf-8").splitlines():
        item = json.loads(line)
        chunk = CorpusChunk(
            chunk_id=item["chunk_id"],
            document=item["document"],
            authority=item["authority"],
            version=item["version"],
            effective_date=item.get("effective_date"),
            part=item.get("part"),
            article=item.get("article"),
            clause=item.get("clause"),
            page=item.get("page"),
            structural_path=item["structural_path"],
            token_count=int(item["token_count"]),
            title=item["title"],
            text=item["text"],
        )
        chunks[chunk.chunk_id] = chunk
    return Corpus(chunks, digest)


@lru_cache(maxsize=1)
def corpus() -> Corpus:
    return read_corpus()
