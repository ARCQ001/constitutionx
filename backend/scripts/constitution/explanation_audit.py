"""Automated comparison of each explanation draft with the text it is bound to (ADR 0019).

Not a review. It flags what a reviewer should look at first, by draft:

- **number not in the source** — a number, number word or fraction the draft states that the
  bound text does not contain (an altered condition, or a fact from elsewhere that must be
  justified: a date from Article 394, the text of another Article it names);
- **exception not mentioned** — the text has a proviso, an "except", "unless" or
  "notwithstanding" clause, and the draft's conditions and explanation never mention one;
- **Article named but not linked** — the draft names an Article that the text does not cite
  and the draft does not list as a connection.

    python -m scripts.constitution.explanation_audit            # writes the findings file
    python -m scripts.constitution.explanation_audit --check    # compare, write nothing
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from scripts.constitution.explanations import Draft, _texts, read_drafts
from scripts.part_iii.source import PROCESSED_DIR

FINDINGS_PATH = PROCESSED_DIR / "reviews" / "explanation_audit.json"
MARKER = re.compile(r"\[\^\d+\]")
NUMBER_WORDS = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    "sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    "hundred|thousand|lakh"
)
FRACTION = re.compile(r"\b(?:one|two|three)[- ](?:half|halves|third|thirds|fourth|fourths)\b")
QUANTITY = re.compile(rf"\b(?:\d[\d,.]*|(?:{NUMBER_WORDS})(?:[- ](?:{NUMBER_WORDS}))*)\b", re.I)
ARTICLE_REF = re.compile(r"\bArticles? (\d{1,3}(?:-?[A-Z]){0,3})\b")  # "Article 371-I"
EXCEPTION_IN_TEXT = re.compile(r"\b(?:Provided|except|unless|notwithstanding)\b", re.I)
EXCEPTION_IN_DRAFT = re.compile(
    r"\b(?:provis\w*|except\w*|unless|notwithstanding|despite|subject to|but not|only if|"
    r"does not|cannot|not\b)",
    re.I,
)


def _plain(text: str) -> str:
    return MARKER.sub("", text).replace("_", "")


REFERENCE = re.compile(
    r"\b(?:Articles?|Parts?|Chapters?|Schedules?|entr(?:y|ies)|paragraphs?|clauses?|sections?|"
    r"sub-clauses?|Lists?|items?|Sl\. No\.)\s+[\dA-Z(][\w()]*"
    r"(?:\s*(?:,|and|or|to|-|–)\s*[\dA-Z(][\w()]*)*",
    re.I,
)


def _quantities(text: str) -> set[str]:
    text = REFERENCE.sub(" ", text)  # "Article 334", "Articles 249 to 253", "clause (2)"
    text = re.sub(r"\(\w{1,4}\)", " ", text)  # clause labels left over: "(2)", "(a)"
    found = {m.group(0).lower().replace(",", "") for m in QUANTITY.finditer(text)}
    found |= {m.group(0).lower().replace(" ", "-") for m in FRACTION.finditer(text)}
    return {q for q in found if q not in {"one"}}  # "one" is mostly an article ("one House")


def _draft_text(draft: Draft) -> str:
    body = draft.body
    parts = [body.goal, body.explanation, *body.who, *body.conditions, body.recap]
    parts += [s.explanation for s in body.sections or ()]
    return " ".join(parts)  # the example is hypothetical by rule: its numbers are invented


def findings_for(draft: Draft, record: Mapping[str, Any]) -> list[dict[str, str]]:
    text = _plain(record["official_text"].split("\n---\n")[0])
    notes = _plain(record["official_text"].partition("\n---\n")[2])
    said = _draft_text(draft)
    found: list[dict[str, str]] = []
    in_source = _quantities(text) | _quantities(notes)
    for quantity in sorted(_quantities(said) - in_source):
        if draft.number and quantity == draft.number.lower():
            continue
        found.append({"kind": "number_not_in_source", "detail": quantity})
    if EXCEPTION_IN_TEXT.search(text) and not EXCEPTION_IN_DRAFT.search(
        " ".join([draft.body.explanation, *draft.body.conditions])
    ):
        found.append({"kind": "exception_not_mentioned", "detail": "the text has a proviso, "
                      "exception or override the draft does not mention"})  # fmt: skip
    cited = set(re.findall(r"\barticles? (\d{1,3}[A-Z]{0,3})\b", text, re.I))
    cited |= {m.group(1) for m in re.finditer(r"\barticles? \d{1,3}[A-Z]{0,3}(?:,| and| or) "
                                              r"(\d{1,3}[A-Z]{0,3})", text, re.I)}  # fmt: skip
    linked = {c.ref.removeprefix("article:") for c in draft.body.connections}
    named = {number.replace("-", "") for number in ARTICLE_REF.findall(said)}
    for number in sorted(named - cited - linked - {draft.number or ""}):
        found.append({"kind": "article_named_not_linked", "detail": f"Article {number}"})
    return found


def audit(drafts: Sequence[Draft]) -> dict[str, Any]:
    texts = _texts()
    by_key: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}
    for draft in drafts:
        flagged = findings_for(draft, texts[draft.key])
        if flagged:
            by_key[draft.key] = {"body_sha256": draft.body_sha256, "findings": flagged}
        for finding in flagged:
            counts[finding["kind"]] = counts.get(finding["kind"], 0) + 1
    return {
        "label": "automated comparison (scripts.constitution.explanation_audit); not a review",
        "drafts_checked": len(drafts),
        "drafts_flagged": len(by_key),
        "counts": dict(sorted(counts.items())),
        "flagged": by_key,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    drafts, errors = read_drafts()
    if errors:
        sys.stderr.write(f"drafts do not check: {errors[:3]}\n")
        return 1
    data = json.dumps(audit(drafts), indent=1, ensure_ascii=False) + "\n"
    if args.check:
        same = FINDINGS_PATH.exists() and FINDINGS_PATH.read_text(encoding="utf-8") == data
        sys.stdout.write("up to date\n" if same else "DIFFERS from the committed findings\n")
        return 0 if same else 1
    FINDINGS_PATH.write_text(data, encoding="utf-8", newline="\n")
    result = json.loads(data)
    sys.stdout.write(f"checked {result['drafts_checked']}; flagged {result['drafts_flagged']}; "
                     f"{result['counts']}\n")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
