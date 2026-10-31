"""Chunk Part III and index it in Chroma — §13 (REQ-ING-003–007), REQ-RAG-002, REQ-COST-006.

Run from ``backend/``::

    python -m scripts.index_part_iii chunks            # write the chunk file + manifest entry
    python -m scripts.index_part_iii chunks --verify   # compare; write nothing
    python -m scripts.index_part_iii upsert --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.index_part_iii upsert --database-url-env DEMO_DATABASE_URL

``chunks`` is deterministic and needs no network. ``upsert`` reads the approved source row's
id from the named database (read-only), embeds every chunk with the configured embedding
model and upserts to the authoritative collection; ``--dry-run`` reports the chunk count,
estimated tokens and the number of embedding calls, and calls nothing (REQ-COST-006). The
collection must carry the configured model, dimension and metric or the run stops before
embedding (REQ-RAG-002).
Credentials come from the environment and are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence

from app.ai.client import GeminiClient
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore, Vector
from app.core.config import Settings, get_settings
from app.core.redis import RedisClient
from scripts.part_iii.artifact import ArtifactError, read_artifact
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
    chunks = build_chunks(read_artifact())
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
    chunks = build_chunks(read_artifact())
    calls = -(-len(chunks) // BATCH)
    sys.stdout.write(
        f"{len(chunks)} chunks, ~{sum(c.token_count for c in chunks)} tokens, "
        f"{calls} embedding call(s) of up to {BATCH}, model {settings.embedding_model}, "
        f"dim {settings.embedding_dim}, namespace {settings.vector_collection}\n"
    )
    async with session_scope(url, read_only=True) as session:
        source = await read_source(session, lock=False)
    if source is None:
        sys.stdout.write("The approved source row is not loaded: nothing indexed.\n")
        return 1
    if dry_run:
        sys.stdout.write("Dry run: no embedding or vector call made.\n")
        return 0
    store = ChromaStore(settings)
    if (dim := await store.dimension()) != settings.embedding_dim:
        sys.stdout.write(f"Index dimension {dim} != EMBEDDING_DIM {settings.embedding_dim}.\n")
        return 1
    # Counted against the shared daily ceilings like the app's own calls (REQ-COST-003).
    client = GeminiClient(settings, DailyQuota(RedisClient(settings), settings))
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start : start + BATCH]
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
    sys.stdout.write(f"Upserted {len(chunks)} vectors.\n")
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
