"""The Content Reviewer's sheet for the 30 Part III records (ADR 0012, A5; OA1, OA16).

One section per Article: where it is printed, its exact extracted text, its
fingerprint, anything the extraction flagged for it, the checklist, and an
**unfilled** ledger line. The template's placeholders cannot pass the ledger
checks, so pasting it unchanged records nothing. The sheet records no
decision and claims no review; it is regenerated from the committed
extraction, and a test keeps it in step.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from scripts.part_iii.artifact import Artifact, ExtractedArticle

_INTRO = """\
# Part III review sheet

Generated from the committed extraction (`backend/data/processed/part_iii_articles.jsonl`,
SHA-256 `{jsonl}`) of the approved PDF (SHA-256 `{source}`). Nothing on this sheet is a
decision: every Article below is an unreviewed draft (ADR 0012 A5, OA16).

For each Article, compare the text with the printed page named, then add one line to
`backend/data/processed/reviews/part_iii.jsonl` — the template below it, with every `<…>`
replaced and each check set to `true` only if you confirmed it. An approval needs all three.
Notes are required either way.

Text form (REQ-CNT-010): one printed clause, proviso or Explanation per line; `_…_` marks
print in italics; `[^n]` marks a footnote or amendment marker, and the notes follow `---`.
Nothing has been corrected: spelling, punctuation and numbering are as printed.
"""


def _template(article: ExtractedArticle, source_sha256: str) -> str:
    entry = {
        "article": article.number,
        "checks": {
            "matches_printed_text": "<true|false>",
            "nothing_added_or_left_out": "<true|false>",
            "number_and_title_correct": "<true|false>",
        },
        "decision": "<approved|rejected>",
        "notes": "<what you compared, and anything wrong>",
        "printed_pages": list(article.printed_pages),
        "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>",
        "reviewer_email": "<your app account email>",
        "source_sha256": source_sha256,
        "text_sha256": article.text_sha256,
    }
    return json.dumps(entry, ensure_ascii=False, sort_keys=True)


def _pages(pages: tuple[int, int]) -> str:
    return str(pages[0]) if pages[0] == pages[1] else f"{pages[0]}–{pages[1]}"


def _section(article: ExtractedArticle, flags: Sequence[str], source_sha256: str) -> str:
    status = "omitted Article — title from the contents" if article.omitted else "in force"
    lines = [
        f"## Article {article.number} — {article.title}",
        "",
        f"- Printed page(s): {_pages(article.printed_pages)} (PDF {_pages(article.pdf_pages)})",
        f"- Status in the source: {status}",
        f"- Text SHA-256: `{article.text_sha256}`",
        *(f"- Flagged by the extraction: {flag}" for flag in flags),
        "",
        "```text",
        article.official_text,
        "```",
        "",
        "- [ ] The text matches the printed page, line for line",
        "- [ ] The Article number and title are correct",
        "- [ ] Nothing is added or left out (notes included)",
        "",
        "Ledger line (template, not a decision):",
        "",
        "```json",
        _template(article, source_sha256),
        "```",
        "",
    ]
    return "\n".join(lines)


def _flags(anomalies: Sequence[Mapping[str, object]]) -> dict[str, list[str]]:
    flags: dict[str, list[str]] = {}
    for anomaly in anomalies:
        number = anomaly.get("article")
        if isinstance(number, str):
            detail = ", ".join(
                f"{key}: {value}"
                for key, value in anomaly.items()
                if key not in {"kind", "article"}
            )
            flags.setdefault(number, []).append(
                f"{anomaly['kind']}" + (f" ({detail})" if detail else "")
            )
    return flags


def review_sheet(artifact: Artifact, anomalies: Sequence[Mapping[str, object]]) -> str:
    flags = _flags(anomalies)
    parts = [_INTRO.format(jsonl=artifact.jsonl_sha256, source=artifact.source_sha256)]
    parts += [
        _section(article, flags.get(article.number, []), artifact.source_sha256)
        for article in artifact.articles
    ]
    return "\n".join(parts)
