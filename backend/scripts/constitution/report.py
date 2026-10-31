"""The Article-by-Article extraction and review report (Learn, 2026-10, ADR 0019).

One row per inventory entry, in printed order: what the source prints (legal status as
printed), how the extraction went, where review stands, and whether an explanation draft
exists. It reads the committed artifacts only (inventory, text, the review ledger, the
explanation drafts); it touches no database and records no approval.

Review words, used strictly:

- **reviewed** — the review ledger (``reviews/part_iii.jsonl``) holds an owner approval for this
  exact text (the same ``text_sha256``);
- **awaiting review** — extracted and checked, not reviewed by anyone. Part V Articles 52, 53 and
  74–78 are in this state (owner decision A is pending).

    python -m scripts.constitution.report            # write
    python -m scripts.constitution.report --check    # compare, write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.constitution.corrections import (
    CONFIRMED_ORPHANS,
    OMISSION_EVIDENCE,
    SOURCE_GAPS,
)
from scripts.constitution.extract import OUTPUT_NAME as TEXT_NAME
from scripts.constitution.inventory import OUTPUT_NAME as INVENTORY_NAME
from scripts.part_iii.source import PROCESSED_DIR

REPORT_PATH = Path(__file__).resolve().parents[3] / "docs/content-review/learn/article-report.md"
LEDGER = Path("reviews") / "part_iii.jsonl"
COMMITTED_FILES = ("part_iii_articles.jsonl", "part_v_executive_articles.jsonl")
DRAFTS_DIR = PROCESSED_DIR / "explanations" / "en"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def review_status(record: Mapping[str, Any], approved: Mapping[str, str]) -> str:
    number = str(record.get("number"))
    if record["kind"] != "article" or number not in approved:
        return "awaiting review"
    if approved[number] == record["text_sha256"]:
        return "reviewed"
    return "DIFFERS from the approved text"  # never expected: the text tests forbid it


def explanation_status(record: Mapping[str, Any], drafts: Mapping[str, str]) -> str:
    if record["kind"] != "article":
        return "—"
    if record["legal_status"] == "omitted":
        return "not written (printed as omitted)"
    if record["key"] not in drafts:
        return "MISSING"
    return "draft" if drafts[record["key"]] == record["text_sha256"] else "STALE draft"


def _pages(record: Mapping[str, Any]) -> str:
    pdf = record["source_pages"]["pdf"]
    return f"{pdf[0]}" if pdf[0] == pdf[-1] else f"{pdf[0]}–{pdf[-1]}"


def _cell(text: str | None) -> str:
    return (text or "").replace("|", "\\|")


def build(directory: Path = PROCESSED_DIR) -> str:
    inventory = json.loads((directory / INVENTORY_NAME).read_text(encoding="utf-8"))
    records = {r["key"]: r for r in _jsonl(directory / TEXT_NAME)}
    approved = {
        r["article"]: r["text_sha256"]
        for r in _jsonl(directory / LEDGER)
        if r["decision"] == "approved"
    }
    drafts = {
        d["key"]: d.get("text_sha256", "")
        for path in sorted((directory / "explanations" / "en").glob("*.json"))
        for d in json.loads(path.read_text(encoding="utf-8"))
    }
    rows, counts = [], Counter[str]()
    for entry in inventory["entries"]:
        record = records[entry["key"]]
        review, explanation = review_status(record, approved), explanation_status(record, drafts)
        counts[f"kind: {record['kind']}"] += 1
        counts[f"extraction: {record['extraction_status']}"] += 1
        counts[f"review: {review}"] += 1
        if record["kind"] == "article":
            counts[f"explanation: {explanation}"] += 1
        rows.append(
            f"| `{record['key']}` | {_cell(record['title'])} | {_pages(record)} "
            f"| {record['legal_status']} | {record['extraction_status']} | {review} "
            f"| {explanation} | `{record['text_sha256'][:12]}` |"
        )
    sources = "\n".join(
        f"- `{name}`: `{_sha(directory / name)}`"
        for name in (INVENTORY_NAME, TEXT_NAME, str(LEDGER), *COMMITTED_FILES)
    )
    summary = "\n".join(f"- {key}: {value}" for key, value in sorted(counts.items()))
    issues = "\n".join(
        [f"- `{key}` — source gap: {evidence}" for key, evidence in SOURCE_GAPS.items()]
        + [
            f'- `{key}` — printed in the contents only; omission evidence from `{unit}`: "{note}"'
            for key, (unit, note) in OMISSION_EVIDENCE.items()
        ]
        + [
            f"- {len(CONFIRMED_ORPHANS)} markers print no note on their page (confirmed on page "
            "images); each carries an editorial note saying so"
        ]
    )
    return (
        "# Article-by-Article report\n\n"
        "Generated by `python -m scripts.constitution.report` from the committed artifacts; "
        '`--check` reproduces it byte for byte. It records no approval. "Legal status" is '
        "only what the approved edition prints (`omitted` or `text_printed`), not a statement "
        "about operation.\n\n"
        f"Approved source: `{inventory['source']['sha256']}`.\n\n"
        f"Artifacts read:\n\n{sources}\n\n"
        f"## Summary\n\n{summary}\n\n"
        f"## Known issues kept as printed or awaiting review\n\n{issues}\n\n"
        "## Entries\n\n"
        "| Key | Title (display policy) | PDF pages | Legal status as printed | Extraction "
        "| Review | Explanation | Text SHA-256 |\n"
        "|---|---|---|---|---|---|---|---|\n" + "\n".join(rows) + "\n"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = build()
    if args.check:
        same = REPORT_PATH.exists() and REPORT_PATH.read_text(encoding="utf-8") == text
        sys.stdout.write("up to date\n" if same else "DIFFERS from the committed report\n")
        return 0 if same else 1
    REPORT_PATH.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(f"wrote {REPORT_PATH.name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
