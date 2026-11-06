"""Calibrate the retrieval threshold on the eval set — REQ-RAG-003, §36.4, ADR 0017.

Run from ``backend/`` with the demo environment and the Part III corpus already indexed::

    python -m scripts.calibrate_retrieval --dry-run   # counts only; no provider call
    python -m scripts.calibrate_retrieval             # embeds the questions, queries Chroma

Thresholds are per embedding model: Chroma returns cosine distance, retrieval uses similarity
``1 - distance``, and a value tuned for one model means nothing for another. For every
question of ``tests/eval/questions.jsonl`` this script embeds the question (Gemini, batched),
queries the authoritative collection, and records the best similarity of a chunk of an
expected Article (answerable) and the top similarity overall (unanswerable). It then reports
the threshold with the best balanced accuracy (answerable hit rate and unanswerable rejection
rate weighted equally) and writes ``tests/eval/calibration-<model>-<dim>.json``. It never
changes configuration: the chosen value is set in ``RETRIEVAL_MIN_SCORE`` by a person.

Only public questions are sent to the provider. Provider errors (including an exhausted free
quota) stop the run; nothing is retried on a paid path.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.ai.client import AiError, GeminiClient
from app.ai.corpus import read_corpus
from app.ai.quota import DailyQuota
from app.ai.retrieval import ChromaStore
from app.core.config import get_settings
from app.core.redis import RedisClient

EVAL = Path(__file__).resolve().parents[1] / "tests" / "eval" / "questions.jsonl"
BATCH = 50


def read_questions(path: Path = EVAL) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def best_threshold(answerable: Sequence[float], unanswerable: Sequence[float]) -> dict[str, float]:
    """The cut with the best balanced accuracy, placed between observed scores (no rounding):
    candidates are midpoints of consecutive distinct scores; ties go to the widest margin."""
    scores = sorted(set(answerable) | set(unanswerable))
    candidates = [0.0, 1.0] + [(x + y) / 2 for x, y in zip(scores, scores[1:], strict=False)]
    best: dict[str, float] = {}
    for t in candidates:
        hit = sum(s >= t for s in answerable) / max(len(answerable), 1)
        reject = sum(s < t for s in unanswerable) / max(len(unanswerable), 1)
        accuracy = (hit + reject) / 2
        margin = min((abs(x - t) for x in scores), default=0.0)
        key = (accuracy, margin)
        if not best or key > (best["balanced_accuracy"], best["margin"]):
            best = {
                "threshold": round(t, 4),
                "answerable_hit_rate": hit,
                "unanswerable_rejection_rate": reject,
                "balanced_accuracy": accuracy,
                "margin": round(margin, 4),
            }
    return best


async def main(dry_run: bool) -> int:
    settings = get_settings()
    questions = [q for q in read_questions() if q["kind"] in ("answerable", "unanswerable")]
    calls = -(-len(questions) // BATCH)
    sys.stdout.write(
        f"{len(questions)} questions; {calls} embedding call(s) to {settings.embedding_model} "
        f"(dim {settings.embedding_dim}); {len(questions)} Chroma queries "
        f"({settings.chroma_mode} mode); no generation call\n"
    )
    if dry_run:
        sys.stdout.write("Dry run: no provider call made.\n")
        return 0
    corpus = read_corpus()
    article_of = {c.chunk_id: c.article for c in corpus.chunks.values()}
    client = GeminiClient(settings, DailyQuota(RedisClient(settings), settings))  # REQ-COST-003
    store = ChromaStore(settings)
    await store.dimension()
    answerable: list[float] = []
    unanswerable: list[float] = []
    misses: list[str] = []
    try:
        for start in range(0, len(questions), BATCH):
            batch = questions[start : start + BATCH]
            vectors, _ = await client.embed([str(q["question"]) for q in batch], kind="query")
            for q, vector in zip(batch, vectors, strict=True):
                matches = await store.query(
                    vector, namespace=settings.vector_collection, top_k=settings.retrieval_top_k
                )
                top = max((m.score for m in matches), default=0.0)
                if q["kind"] == "unanswerable":
                    unanswerable.append(top)
                    continue
                expected = set(q["expected_articles"])
                hits = [m.score for m in matches if article_of.get(m.id) in expected]
                answerable.append(max(hits, default=0.0))
                if not hits:
                    misses.append(str(q["id"]))
    except AiError as error:
        sys.stdout.write(f"Stopped: {error} (no retry; free-tier quota may be exhausted)\n")
        return 1
    report = {
        "embedding_model": settings.embedding_model,
        "embedding_dim": settings.embedding_dim,
        "top_k": settings.retrieval_top_k,
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "expected_article_not_in_top_k": misses,
        **best_threshold(answerable, unanswerable),
    }
    out = EVAL.parent / f"calibration-{settings.embedding_model}-{settings.embedding_dim}.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    raise SystemExit(asyncio.run(main(parser.parse_args().dry_run)))
