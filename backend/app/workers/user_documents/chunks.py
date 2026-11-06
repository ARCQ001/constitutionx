"""Chunking a user document within its page metadata — REQ-ING-009, §16.3; ADR 0016.

Paragraphs are taken in page order and grouped up to ``TARGET_TOKENS`` (estimated as
``ceil(chars / 4)``, as for the authoritative corpus). A chunk may span pages; it records the
first and last page it draws from, which is what a document citation shows. A paragraph
longer than the target is split at sentence ends, never mid-word. Chunk ids are
``sha256(document_id|chunk_index)[:32]``, so they are unique per document and stable.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.workers.user_documents.pdf import Page

TARGET_TOKENS = 600


def tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class DocChunk:
    chunk_id: str
    chunk_index: int
    page_from: int
    page_to: int
    text: str
    token_count: int


def _pieces(text: str) -> list[str]:
    if tokens(text) <= TARGET_TOKENS:
        return [text]
    sentences = re.split(r"(?<=[.!?।])\s+", text)
    out: list[str] = []
    current = ""
    for sentence in sentences:
        while tokens(sentence) > TARGET_TOKENS:  # one very long "sentence": cut on spaces
            space = sentence.rfind(" ", 0, TARGET_TOKENS * 4)
            cut = space if space > 0 else TARGET_TOKENS * 4
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and tokens(current + " " + sentence) > TARGET_TOKENS:
            out.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        out.append(current)
    return out


def chunk_pages(document_id: str, pages: Sequence[Page]) -> list[DocChunk]:
    paragraphs = [(p.number, piece) for p in pages if p.text for piece in _pieces(p.text)]
    chunks: list[DocChunk] = []
    text, first, last = "", 0, 0

    def flush() -> None:
        index = len(chunks)
        chunk_id = hashlib.sha256(f"{document_id}|{index}".encode()).hexdigest()[:32]
        chunks.append(DocChunk(chunk_id, index, first, last, text, tokens(text)))

    for page, piece in paragraphs:
        if text and tokens(f"{text}\n{piece}") > TARGET_TOKENS:
            flush()
            text = ""
        if not text:
            first = page
        text = f"{text}\n{piece}".strip()
        last = page
    if text:
        flush()
    return chunks
