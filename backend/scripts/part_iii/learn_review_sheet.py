"""The Content Reviewer's sheet for the eight Learn module records (ADR 0013, A9, A10; R7).

One section per module, in printed order: the heading exactly as printed, where
it is printed, the Articles printed under it and the Articles it links (31, 31D
and 32A are printed, never linked: A1, A8), its review fingerprint, the
checklist, and an **unfilled** ledger line in the exact form ``learn_ledger``
validates. The template's placeholders cannot pass the ledger checks, so
pasting it unchanged records nothing. The sheet records no decision and claims
no review; it is regenerated from the committed module records, and a test
keeps it in step. Nothing here reads a database.
"""

from __future__ import annotations

import json

from scripts.part_iii.learn_artifact import ExtractedModule, LearnArtifact

_INTRO = """\
# Learn module review sheet

Generated from the committed module records (`backend/data/processed/learn_modules.jsonl`,
SHA-256 `{jsonl}`), derived from the committed Part III extraction (SHA-256 `{derived}`) of
the approved PDF (SHA-256 `{source}`). Nothing on this sheet is a decision: every module below
is an unreviewed draft (ADR 0013, A9).

For each module, open the printed page named and confirm the four checks: the title is the
printed sub-heading character for character, brackets included; its position is its printed
order among the eight titled sub-headings; its linked Articles are exactly those printed under
it, less any omitted Article, in printed order; and the source is the approved PDF, with the
topic `Fundamental Rights` and no objective or body text. Then add one line to
`backend/data/processed/reviews/learn_modules.jsonl`: the template below the module, with
every `<…>` replaced and each check set to `true` only if you confirmed it. An approval needs
all four. Notes are required either way.

One decision per module (R7): an approval, or a rejection followed, after a later review of
the same record, by one approval. A decision binds to the module's review fingerprint: if
the record changes, the decision is stale (A10). Article 31 is printed under the omitted
sub-heading `* * * *` and has no module (A1).
"""


def _template(module: ExtractedModule, source_sha256: str) -> str:
    entry = {
        "checks": {
            "articles_match_printed_list": "<true|false>",
            "order_matches_print": "<true|false>",
            "source_and_empty_text_confirmed": "<true|false>",
            "title_matches_printed_heading": "<true|false>",
        },
        "decision": "<approved|rejected>",
        "notes": "<what you compared, and anything wrong>",
        "order_index": module.order_index,
        "review_sha256": module.review_sha256,
        "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>",
        "reviewer_email": "<your app account email>",
        "source_sha256": source_sha256,
        "title": module.title,
    }
    return json.dumps(entry, ensure_ascii=False, sort_keys=True)


def _numbers(numbers: tuple[str, ...]) -> str:
    return ", ".join(numbers) if numbers else "none"


def _section(module: ExtractedModule, count: int, source_sha256: str) -> str:
    not_linked = tuple(n for n in module.printed_articles if n not in module.article_numbers)
    lines = [
        f"## Module {module.order_index} — {module.title}",
        "",
        f"- Order: {module.order_index} of {count}, in printed order",
        f"- Printed sub-heading: `{module.title}`",
        f"- PDF page {module.heading_pdf_page} (derived reference page "
        f"{module.heading_printed_page}; the PDF prints no page numbers)",
        f"- Articles printed under it: {_numbers(module.printed_articles)}",
        f"- Articles linked (explains): {_numbers(module.article_numbers)}",
        f"- Printed but not linked (omitted, A8): {_numbers(not_linked)}",
        f"- Topic: {module.topic}; objective and body: none",
        f"- Review SHA-256: `{module.review_sha256}`",
        "",
        "- [ ] The title is the printed sub-heading, character for character",
        "- [ ] The order is the printed order among the eight titled sub-headings",
        "- [ ] The linked Articles are those printed under it, less any omitted, in order",
        "- [ ] The source is the approved PDF; topic as above; no objective or body",
        "",
        "Ledger line (template, not a decision):",
        "",
        "```json",
        _template(module, source_sha256),
        "```",
        "",
    ]
    return "\n".join(lines)


def review_sheet(artifact: LearnArtifact) -> str:
    """The whole sheet, deterministically, from the checked module records."""
    parts = [
        _INTRO.format(
            jsonl=artifact.jsonl_sha256,
            derived=artifact.derived_from_sha256,
            source=artifact.source_sha256,
        )
    ]
    count = len(artifact.modules)
    parts += [_section(module, count, artifact.source_sha256) for module in artifact.modules]
    return "\n".join(parts)
