"""Chunk Part III (and the approved Part V Articles) and index them in Chroma — §13
(REQ-ING-003–007), REQ-RAG-002, REQ-COST-006.

Run from ``backend/``::

    python -m scripts.index_part_iii chunks            # write the chunk file + manifest entry
    python -m scripts.index_part_iii chunks --verify   # compare; write nothing
    python -m scripts.index_part_iii upsert --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.index_part_iii upsert --database-url-env DEMO_DATABASE_URL

``chunks`` is deterministic and needs no network. ``upsert`` reads the approved source row's
id from the named database (read-only), embeds every chunk the collection does not already
hold with the same text (each vector records its chunk's ``text_sha256``) with the configured
embedding model and upserts it to the authoritative collection, so a repeated run embeds
nothing; ``--dry-run`` reports the chunk count, how many are already indexed and the number
of embedding calls, and embeds nothing (REQ-COST-006). The collection must carry the
configured model, dimension and metric or the run stops before embedding (REQ-RAG-002).

Part V: on 1 Nov 2026 the owner authorized indexing the approved public texts of Articles
52, 53 and 74–78 (``PART_V_INDEXED``). Each is taken from the Part V extraction and must be
identical to the approved whole-Constitution record (its ``text_sha256``), or nothing is
written. This adds approved sources to retrieval; it approves no new content.
Credentials come from the environment and are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from collections.abc import Sequence

from app.ai.client import GeminiClient
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore, Vector
from app.core.config import Settings, get_settings
from app.core.redis import RedisClient
from scripts.constitution.load import read_corpus
from scripts.part_iii.artifact import ArtifactError, ExtractedArticle, read_artifact
from scripts.part_iii.chunks import (
    CHUNKS_NAME,
    MANIFEST_KEY,
    Chunk,
    build_chunks,
    chunks_jsonl,
    manifest_entry,
)
from scripts.part_iii.db import session_scope
from scripts.part_iii.source import MANIFEST_NAME, PROCESSED_DIR
from scripts.quiz.target import TargetError, resolve_target
from scripts.role_play.store import read_source

BATCH = 50
# The owner's authorization of 1 Nov 2026: these approved Part V Articles join retrieval.
PART_V_INDEXED = ("52", "53", "74", "75", "76", "77", "78")


def part_v_articles() -> list[ExtractedArticle]:
    """The authorized Part V Articles, each checked against its approved record."""
    from scripts.part_v.artifact import combined_corpus

    by_number = combined_corpus().by_number()
    approved = {r["key"]: r["text_sha256"] for r in read_corpus().records}
    articles = []
    for number in PART_V_INDEXED:
        article = by_number[number]
        digest = hashlib.sha256(article.official_text.encode("utf-8")).hexdigest()
        if digest != approved.get(f"article:{number}"):
            raise ArtifactError(f"Article {number} differs from its approved record")
        articles.append(article)
    return articles


# Owner's standing authorization of 1 Nov 2026 (midday): the approved Articles cited by the
# agent-prepared Scenario Engine and Role Play content of that day join retrieval.
CITED_INDEXED = (
    "5", "7", "8", "9", "10", "58", "61", "72", "84", "85", "88", "93", "94", "95", "96",
    "99", "100", "101", "102", "105", "108", "109", "110", "111", "113", "114", "118", "123",
    "124", "148", "149", "150", "151", "154", "155", "156", "161", "163", "164", "166", "167",
    "174", "200", "201", "213", "215", "216", "217", "223", "226", "227", "228", "229", "235",
    "243A", "243C", "243D", "243E", "243F", "243G", "243H", "243J", "243K", "243Q", "243R",
    "243S", "243T", "243U", "243W", "243X", "243Z", "243ZA", "300A", "311", "317", "324",
    "325", "326", "327", "329", "352", "356", "361", "368",
)  # fmt: skip


def cited_articles() -> list[tuple[ExtractedArticle, str, str | None]]:
    """The authorized Articles outside Part III and Part V (Chapter I), each with its Part and
    Chapter, checked against its approved record (its printed words)."""
    from scripts.part_v.artifact import _words, whole_corpus

    by_number = whole_corpus().by_number()
    records = {r["key"]: r for r in read_corpus().records}
    out = []
    for number in CITED_INDEXED:
        article, record = by_number[number], records[f"article:{number}"]
        if article.omitted or article.official_text != _words(record["official_text"]):
            raise ArtifactError(f"Article {number} differs from its approved record")
        out.append((article, str(record.get("part") or ""), record.get("chapter")))
    return out


def indexed_chunks() -> list[Chunk]:
    return build_chunks(read_artifact(), part_v_articles(), cited_articles())


def text_sha256(chunk: Chunk) -> str:
    return hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()


def pending(
    chunks: Sequence[Chunk], stored: dict[str, dict[str, object]], source_id: str
) -> list[Chunk]:
    """The chunks the collection does not hold with this text and source (to embed)."""
    return [
        c
        for c in chunks
        if stored.get(c.chunk_id, {}).get("text_sha256") != text_sha256(c)
        or stored[c.chunk_id].get("source_id") != source_id
    ]


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["chunks", "upsert"])
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--database-url-env")
    return parser.parse_args(argv)


def _chunks(verify: bool) -> int:
    # The recorded model and dimension are the configured defaults (§39), so the committed
    # manifest never depends on one machine's environment; ``upsert`` checks the live values.
    fields = Settings.model_fields
    chunks = indexed_chunks()
    jsonl = chunks_jsonl(chunks)
    entry = manifest_entry(
        chunks, jsonl, fields["embedding_model"].default, fields["embedding_dim"].default
    )
    manifest_path = PROCESSED_DIR / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    out = PROCESSED_DIR / CHUNKS_NAME
    if verify:
        same = out.exists() and out.read_bytes() == jsonl and manifest.get(MANIFEST_KEY) == entry
        sys.stdout.write(f"{CHUNKS_NAME}: {'identical' if same else 'DIFFERENT'}\n")
        return 0 if same else 1
    out.write_bytes(jsonl)
    manifest[MANIFEST_KEY] = entry
    manifest_path.write_bytes(  # the extractor's exact convention (pipeline.py)
        (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    )
    sys.stdout.write(f"wrote {len(chunks)} chunks ({entry['tokens_total']} est. tokens)\n")
    return 0


def _metadata(chunk: Chunk, source_id: str) -> dict[str, object]:
    meta: dict[str, object] = {
        "chunk_id": chunk.chunk_id,
        "document": chunk.document,
        "source_id": source_id,
        "source_type": chunk.source_type,
        "authority": chunk.authority,
        "version": chunk.version,
        "effective_date": chunk.effective_date,
        "part": chunk.part,
        "article": chunk.article,
        "page": chunk.page,
        "structural_path": chunk.structural_path,
        "token_count": chunk.token_count,
        "text_sha256": text_sha256(chunk),
    }
    return {k: v for k, v in meta.items() if v is not None}  # Chroma metadata takes no nulls


async def _upsert(url: str, dry_run: bool) -> int:
    settings = get_settings()
    fields = Settings.model_fields
    if (settings.embedding_model, settings.embedding_dim) != (
        fields["embedding_model"].default,
        fields["embedding_dim"].default,
    ):
        sys.stdout.write("EMBEDDING_MODEL/EMBEDDING_DIM differ from the manifest; re-chunk.\n")
        return 1
    chunks = indexed_chunks()
    async with session_scope(url, read_only=True) as session:
        source = await read_source(session, lock=False)
    if source is None:
        sys.stdout.write("The approved source row is not loaded: nothing indexed.\n")
        return 1
    store = ChromaStore(settings)
    if (dim := await store.dimension()) != settings.embedding_dim:
        sys.stdout.write(f"Index dimension {dim} != EMBEDDING_DIM {settings.embedding_dim}.\n")
        return 1
    stored = await store.stored_metadata(
        [c.chunk_id for c in chunks], namespace=settings.vector_collection
    )
    todo = pending(chunks, stored, str(source.id))
    calls = -(-len(todo) // BATCH)
    sys.stdout.write(
        f"{len(chunks)} chunks, {len(chunks) - len(todo)} already indexed with the same text; "
        f"{len(todo)} to embed (~{sum(c.token_count for c in todo)} tokens, {calls} embedding "
        f"call(s) of up to {BATCH}), model {settings.embedding_model}, "
        f"dim {settings.embedding_dim}, namespace {settings.vector_collection}\n"
    )
    if dry_run:
        sys.stdout.write("Dry run: no embedding call made, nothing written.\n")
        return 0
    # Counted against the shared daily ceilings like the app's own calls (REQ-COST-003).
    client = GeminiClient(settings, DailyQuota(RedisClient(settings), settings))
    for start in range(0, len(todo), BATCH):
        batch = todo[start : start + BATCH]
        vectors, _ = await client.embed(
            [c.text for c in batch], kind="document", titles=[c.title for c in batch]
        )
        await store.upsert(
            [
                Vector(c.chunk_id, v, _metadata(c, str(source.id)))
                for c, v in zip(batch, vectors, strict=True)
            ],
            namespace=settings.vector_collection,
        )
    sys.stdout.write(f"Upserted {len(todo)} vectors; {len(chunks)} chunks indexed.\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        if args.command == "chunks":
            return _chunks(args.verify)
        if not args.database_url_env:
            raise TargetError("--database-url-env is required")
        target = resolve_target(args.database_url_env, None, write=False)
        sys.stdout.write(target.describe() + "\n")
    except (ArtifactError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_upsert(target.url, args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
