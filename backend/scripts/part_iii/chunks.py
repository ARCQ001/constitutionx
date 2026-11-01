"""Structural chunks of the committed Part III extraction — §13 (REQ-ING-003/004/006/007).

Pure and deterministic: the same extraction gives byte-identical chunks. Structure first:
one Article is one chunk when it fits ``MAX_TOKENS``; a longer Article is split between
printed paragraphs (clause, sub-clause, proviso, Explanation — never inside one), with the
last paragraph of a chunk repeated at the start of the next for about 10–15% overlap.
Footnotes stay with the Article's last chunk. An omitted Article is one chunk holding the
source's omission note, so "Article 31" is answered from the source, not refused. Short
Articles stay whole although they are below the 500-token target: an Article is never merged
with another (structure first).

Tokens are estimated as ``ceil(characters / 4)`` (recorded in the manifest as the
estimator); the provider's count is not needed to keep chunks inside the budget.

``chunk_id = sha256(document|version|structural_path|chunk_index)[:32]`` (REQ-ING-003).
``source_id`` is environment-specific (a database row), so the committed file records the
source by document and version and the indexer adds the row id at upsert (ADR 0016).

Part V: the owner authorized on 1 Nov 2026 indexing the approved texts of Articles 52, 53 and
74–78 (Chapter I, The Executive) for retrieval. They are chunked by the same rules under
``Part V/Article N``; every Part III chunk, and so its id, is unchanged.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from scripts.part_iii.artifact import Artifact, ExtractedArticle
from scripts.part_iii.source import SOURCE

MAX_TOKENS = 900
TARGET_TOKENS = 700
ESTIMATOR = "ceil(chars/4)"
CHUNKS_NAME = "canonical-constitution_chunks.jsonl"
MANIFEST_KEY = "canonical_chunks"


def tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document: str
    source_type: str
    authority: str
    version: str
    effective_date: str
    part: str
    chapter: str | None
    article: str
    clause: str | None
    section: str | None
    page: int
    pdf_page: int
    media_id: None
    start_seconds: None
    end_seconds: None
    structural_path: str
    chunk_index: int
    token_count: int
    title: str
    text: str


def _chunk_id(path: str, index: int) -> str:
    key = f"{SOURCE['document']}|{SOURCE['version']}|{path}|{index}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def _groups(body: list[str]) -> list[list[str]]:
    groups: list[list[str]] = [[]]
    for line in body:
        current = groups[-1]
        if current and tokens("\n".join([*current, line])) > TARGET_TOKENS:
            groups.append([current[-1], line])  # overlap: the previous paragraph again
        else:
            current.append(line)
    return groups


def article_chunks(
    article: ExtractedArticle, part: str = "III", chapter: str | None = None
) -> list[Chunk]:
    body_text, _, notes = article.official_text.partition("\n---\n")
    path = f"Part {part}/Article {article.number}"
    whole = tokens(article.official_text) <= MAX_TOKENS
    groups = [[article.official_text]] if whole else _groups(body_text.splitlines())
    if notes and not whole:
        tail = ["---", *notes.splitlines()]
        if tokens("\n".join([*groups[-1], *tail])) <= MAX_TOKENS:
            groups[-1] = [*groups[-1], *tail]
        else:
            groups.append(tail)  # the notes as their own chunk of the same Article
    chunks = []
    for index, group in enumerate(groups):
        text = "\n".join(group)
        if len(groups) > 1 and index > 0:
            text = f"Article {article.number} ({article.title}), continued:\n{text}"
        chunks.append(
            Chunk(
                chunk_id=_chunk_id(path, index),
                document=SOURCE["document"],
                source_type="constitution",
                authority=SOURCE["authority"],
                version=SOURCE["version"],
                effective_date=SOURCE["effective_date"],
                part=part,
                chapter=chapter,
                article=article.number,
                clause=None,
                section=None,
                page=article.printed_pages[0],
                pdf_page=article.pdf_pages[0],
                media_id=None,
                start_seconds=None,
                end_seconds=None,
                structural_path=path,
                chunk_index=index,
                token_count=tokens(text),
                title=f"Article {article.number}. {article.title}",
                text=text,
            )
        )
    return chunks


def build_chunks(
    part_iii: Artifact,
    part_v: Sequence[ExtractedArticle] = (),
    others: Sequence[tuple[ExtractedArticle, str, str | None]] = (),
) -> list[Chunk]:
    """Part III's chunks, then those of the given Part V (Chapter I) Articles, then any other
    approved Articles with their own Part and Chapter."""
    return (
        [c for article in part_iii.articles for c in article_chunks(article)]
        + [c for article in part_v for c in article_chunks(article, part="V", chapter="I")]
        + [c for article, part, chapter in others for c in article_chunks(article, part, chapter)]
    )


def chunks_jsonl(chunks: list[Chunk]) -> bytes:
    lines = [json.dumps(asdict(c), sort_keys=True, ensure_ascii=False) for c in chunks]
    return ("\n".join(lines) + "\n").encode("utf-8")


def manifest_entry(
    chunks: list[Chunk], jsonl: bytes, embedding_model: str, dim: int
) -> dict[str, object]:
    return {
        "output": CHUNKS_NAME,
        "sha256": hashlib.sha256(jsonl).hexdigest(),
        "chunks": len(chunks),
        "tokens_total": sum(c.token_count for c in chunks),
        "tokens_max": max(c.token_count for c in chunks),
        "params": {
            "max_tokens": MAX_TOKENS,
            "target_tokens": TARGET_TOKENS,
            "overlap": "one paragraph",
            "estimator": ESTIMATOR,
        },
        "embedding_model": embedding_model,
        "embedding_dim": dim,
        "namespace": "constitutionx-authoritative",
    }
