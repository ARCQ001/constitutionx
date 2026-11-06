"""Citation validation — §16.2 (REQ-CIT-002), §33 (REQ-DEF-006/007).

Pure and deterministic: no I/O, no model call. The caller supplies this request's retrieval
set and the facts the database holds (resolvable sources, Article numbers, case names); the
validator says whether an answer may be served. It runs on every AI answer, with no bypass.

Steps, as numbered in §16.2:

1. every claim carries at least one ``chunk_id``;
2. every ``chunk_id`` is in **this** request's retrieval set (fabricated ids are blocked);
3. every cited chunk's ``source_id`` resolves to a ``content_source`` row;
4. every Article named in the answer exists in ``article``;
5. every Article named in the answer is in the retrieved chunks' metadata;
6. every case named in the answer exists in ``case``;
7. a claim grounded in a video chunk carries ``media_id`` and ``start_seconds``.

Step 8 (one stricter retry, then ``AI_CITATION_VALIDATION_FAILED``) belongs to the caller,
which acts on :class:`Verdict`. Article numbers are recognised in English ("Article 21",
"Art. 21A", "Articles 14 and 21"), Hindi ("अनुच्छेद २१") and Hinglish ("anuchhed 21"), with
Devanagari digits normalised.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")

_NUMBER = r"\d{1,3}[A-Z]{0,2}"
_ARTICLE_WORD = r"(?:articles?|arts?\.?|अनुच्छेद(?:ों)?|anuchh?e?d|anuched|anuchchhed)"
_ARTICLE = re.compile(
    rf"\b{_ARTICLE_WORD}\s*({_NUMBER}(?:\s*(?:,|and|or|&|और|aur|से|to|-)\s*{_NUMBER})*)",
    re.IGNORECASE,
)
_ONE_NUMBER = re.compile(_NUMBER, re.IGNORECASE)

# "Maneka Gandhi v. Union of India", "Kesavananda Bharati vs State of Kerala".
_CASE = re.compile(
    r"\b((?:[A-Z][\w.'&-]*\s+){0,5}[A-Z][\w.'&-]*)\s+(?:v\.|vs\.?|versus)\s+"
    r"((?:[A-Z][\w.'&-]*\s*){1,6})",
)


class Failure(StrEnum):
    CLAIM_WITHOUT_CHUNK = "claim_without_chunk"  # step 1
    CHUNK_NOT_RETRIEVED = "chunk_not_retrieved"  # step 2
    SOURCE_UNRESOLVED = "source_unresolved"  # step 3
    UNKNOWN_ARTICLE = "unknown_article"  # step 4
    ARTICLE_NOT_IN_CONTEXT = "article_not_in_context"  # step 5
    UNKNOWN_CASE = "unknown_case"  # step 6
    VIDEO_WITHOUT_TIMESTAMP = "video_without_timestamp"  # step 7


@dataclass(frozen=True)
class RetrievedChunk:
    """The metadata of one chunk in this request's retrieval set (§13)."""

    chunk_id: str
    source_id: uuid.UUID
    article: str | None = None
    media_id: uuid.UUID | None = None
    start_seconds: float | None = None


@dataclass(frozen=True)
class Claim:
    text: str
    chunk_ids: Sequence[str]


@dataclass(frozen=True)
class Facts:
    """What the database holds, looked up by the caller before validating."""

    sources: frozenset[uuid.UUID]
    articles: frozenset[str]
    cases: frozenset[str]


@dataclass(frozen=True)
class Verdict:
    failures: tuple[tuple[Failure, str], ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.failures


def normalise_article(value: str) -> str:
    """ "21a" → "21A"; Devanagari digits → ASCII."""
    return value.translate(_DEVANAGARI).strip().upper()


def articles_in(text: str) -> set[str]:
    """Every Article number the text names."""
    found: set[str] = set()
    for match in _ARTICLE.finditer(text.translate(_DEVANAGARI)):
        found.update(normalise_article(n) for n in _ONE_NUMBER.findall(match.group(1)))
    return found


def cases_in(text: str) -> set[tuple[str, str]]:
    """Every "X v. Y" the text names, as (left words, right words), whitespace-normalised.

    The pattern may take in a capitalised word on either side ("In X v. Y"), so matching
    against known cases is by suffix and prefix (:func:`_known`), never by equality.
    """
    return {
        (" ".join(left.split()), " ".join(right.split()).rstrip(".,;:"))
        for left, right in _CASE.findall(text)
    }


def _split_case(name: str) -> tuple[str, str] | None:
    parts = re.split(r"\s+(?:v\.|vs\.?|versus)\s+", " ".join(name.split()), maxsplit=1)
    return (parts[0].casefold(), parts[1].casefold()) if len(parts) == 2 else None


def case_known(candidate: tuple[str, str], name: str) -> bool:
    """Whether ``candidate`` (from :func:`cases_in`) is the known case ``name``."""
    split = _split_case(name)
    return split is not None and _known(candidate, [split])


def _known(candidate: tuple[str, str], known: Iterable[tuple[str, str]]) -> bool:
    left, right = candidate[0].casefold(), candidate[1].casefold()
    return any(
        (left == k_left or left.endswith(" " + k_left))
        and (right == k_right or right.startswith(k_right + " "))
        for k_left, k_right in known
    )


def _claim_failures(
    claims: Sequence[Claim], retrieved: Mapping[str, RetrievedChunk], facts: Facts
) -> list[tuple[Failure, str]]:
    """Steps 1, 2, 3 and 7."""
    failures: list[tuple[Failure, str]] = []
    for claim in claims:
        if not claim.chunk_ids:
            failures.append((Failure.CLAIM_WITHOUT_CHUNK, claim.text[:80]))
        for chunk_id in claim.chunk_ids:
            chunk = retrieved.get(chunk_id)
            if chunk is None:
                failures.append((Failure.CHUNK_NOT_RETRIEVED, chunk_id))
                continue
            if chunk.source_id not in facts.sources:
                failures.append((Failure.SOURCE_UNRESOLVED, chunk_id))
            if chunk.media_id is not None and chunk.start_seconds is None:
                failures.append((Failure.VIDEO_WITHOUT_TIMESTAMP, chunk_id))
    return failures


def _article_failures(
    text: str, retrieved: Mapping[str, RetrievedChunk], facts: Facts
) -> list[tuple[Failure, str]]:
    """Steps 4 and 5."""
    in_context = {normalise_article(c.article) for c in retrieved.values() if c.article}
    failures: list[tuple[Failure, str]] = []
    for article in sorted(articles_in(text)):
        if article not in facts.articles:
            failures.append((Failure.UNKNOWN_ARTICLE, article))
        elif article not in in_context:
            failures.append((Failure.ARTICLE_NOT_IN_CONTEXT, article))
    return failures


def _case_failures(text: str, facts: Facts) -> list[tuple[Failure, str]]:
    """Step 6."""
    known = [k for k in (_split_case(name) for name in facts.cases) if k is not None]
    return [
        (Failure.UNKNOWN_CASE, f"{left} v. {right}")
        for left, right in sorted(cases_in(text))
        if not _known((left, right), known)
    ]


def validate(
    answer: str,
    claims: Iterable[Claim],
    retrieved: Mapping[str, RetrievedChunk],
    facts: Facts,
) -> Verdict:
    """§16.2 steps 1–7 over one answer. An empty failure list means it may be served."""
    claim_list = list(claims)
    text = " ".join([answer, *(claim.text for claim in claim_list)])
    return Verdict(
        (
            *_claim_failures(claim_list, retrieved, facts),
            *_article_failures(text, retrieved, facts),
            *_case_failures(text, facts),
        )
    )
