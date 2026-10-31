"""Scenario Engine reviewed content: validate, review sheet, load drafts, apply the ledger (D7).

Run from ``backend/``, naming the database explicitly for anything that connects::

    python -m scripts.scenario_content validate
    python -m scripts.scenario_content sheet            # writes the review sheet
    python -m scripts.scenario_content load --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.scenario_content apply --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.scenario_content link --database-url-env DEMO_DATABASE_URL --dry-run

The candidate file and the Part III extraction are checked before any connection. A write
run is one transaction (the source row locked first); it writes everything planned or
nothing. ``load`` inserts drafts only; ``apply`` writes only what the reviewer's ledger
decides; ``link`` relates each scenario to the Role Play scenario its candidate says it
assesses (ADR 0018), once both rows exist, and never updates or removes a link. No tool
writes the ledger. The disposable test database is refused for writes.
Exit status: 0 done; 1 refused, a conflict or problem (nothing written).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from scripts.part_iii.artifact import Artifact, ArtifactError, ExtractedArticle
from scripts.part_iii.db import session_scope
from scripts.part_iii.source import EXPECTED_SHA256, PROCESSED_DIR
from scripts.part_v.artifact import combined_corpus
from scripts.quiz.target import TargetError, resolve_target
from scripts.role_play_content import clause_text
from scripts.scenario.candidates import CandidateError, CandidateSet, Scenario, read_candidates
from scripts.scenario.ledger import ScenarioLedgerError, read_ledger
from scripts.scenario.store import (
    apply_links,
    apply_load,
    apply_reviews,
    plan_links,
    plan_load,
    plan_reviews,
    read_source,
)

SHEET_PATH = PROCESSED_DIR / "reviews" / "scenario_review_sheet.md"


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["validate", "sheet", "load", "apply", "link"])
    parser.add_argument(
        "--candidates",
        type=Path,
        default=None,
        help="a candidate file other than the default (checked against Part III and Part V)",
    )
    parser.add_argument("--database-url-env")
    parser.add_argument("--expect-database")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-no-changes", action="store_true")
    return parser.parse_args(argv)


def sheet(candidates: CandidateSet, part_iii: Artifact) -> str:
    articles = part_iii.by_number()
    out = [
        "# Scenario Engine review sheet",
        "",
        "Generated from `docs/content-review/scenario_candidates.json`. Review each scenario",
        "with the cited pages of the approved PDF open (SHA-256 "
        f"`{EXPECTED_SHA256[:16]}…`). Record a decision only in",
        "`backend/data/processed/reviews/scenario.jsonl`; nothing here is a decision.",
        "",
        "Each rule assesses a *possible* action on the user's facts; it is not a finding that",
        "the action happened. Explanations are paraphrases; quotes are verbatim from the",
        "committed extraction (checked by `validate`).",
        "",
    ]
    for candidate in candidates.scenarios:
        out += _scenario_section(candidate.scenario, candidate.review_sha256, articles)
    return "\n".join(out) + "\n"


def _scenario_section(
    s: Scenario, fingerprint: str, articles: Mapping[str, ExtractedArticle]
) -> list[str]:
    out = [
        f"## {s.title} (`{s.scenario_key}`, version {s.version})",
        "",
        f"- review_sha256: `{fingerprint}`",
        f"- origin: {s.origin} (drafted by the coding agent; the agent cannot approve it)",
        f"- Category / difficulty: {s.category} / {s.difficulty}",
        f"- Description: {s.description}",
        f"- Prompt to the user: {s.initial_context}",
        "",
        "### Facts and the question asked when one is missing",
        "",
        *[f"- `{f.key}` — {f.question}" for f in s.facts],
        "",
    ]
    for rule in s.rules:
        ref = rule.references[0]
        when = " AND ".join(f"{p.fact} {p.op} {p.value}" for p in rule.condition.all)
        if rule.condition.any:
            either = " OR ".join(f"{p.fact} {p.op} {p.value}" for p in rule.condition.any)
            when = f"{when} AND ({either})" if when else either
        out += [
            f"### Rule `{rule.rule_key}` — {rule.status.upper()} (priority {rule.priority})",
            "",
            f"- Action assessed (hypothetical): {rule.action}",
            f"- When: {when}",
            f"- Required facts: {', '.join(rule.required_facts)}",
            f"- {rule.explanation}",
            *[f"- Quote (verbatim): “{q}”" for q in rule.quotes],
            f"- Source: Art. {ref.article_number}{ref.clause or ''}, "
            f"PDF p. {ref.pdf_page} (derived reference p. {ref.printed_page})",
            "",
        ]
    out += ["### Cited text (as committed in the Part III extraction)", ""]
    cited = sorted(
        {(r.references[0].article_number, r.references[0].clause) for r in s.rules},
        key=lambda x: (x[0], x[1] or ""),
    )
    for number, clause in cited:
        text = clause_text(articles[number].official_text, clause)
        out += [
            f"**Article {number}{clause or ''}**",
            "",
            *[f"> {line}" for line in text.splitlines()],
            "",
        ]
    out += [
        "Checks for an approval (all must be true): facts_neutral_and_complete, "
        "rules_match_cited_clauses, citations_and_pages_correct, nothing_reads_as_legal_advice.",
        "",
    ]
    return out


async def _link(session: AsyncSession, args: argparse.Namespace, candidates: CandidateSet) -> int:
    links = await plan_links(session, candidates)
    sys.stdout.write(links.report())
    if args.expect_no_changes:
        return 1 if links.inserts else 0
    if args.dry_run:
        sys.stdout.write("Dry run: nothing written.\n")
        return 0
    count = await apply_links(session, links)
    sys.stdout.write(f"Linked {count} scenario(s) to the Role Play scenario they assess.\n")
    return 0


async def _connected(args: argparse.Namespace, url: str, candidates: CandidateSet) -> int:
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        source = await read_source(session, lock=not read_only)
        if source is None:
            sys.stdout.write("The approved source row is not loaded: nothing written.\n")
            return 1
        if args.command == "load":
            plan = await plan_load(session, candidates, source)
            sys.stdout.write(plan.report())
            if not plan.ok:
                sys.stdout.write("Conflicts: nothing written.\n")
                return 1
            if args.expect_no_changes:
                return 1 if plan.inserts else 0
            if args.dry_run:
                sys.stdout.write("Dry run: nothing written.\n")
                return 0
            count = await apply_load(session, candidates, source, plan)
            sys.stdout.write(
                f"Inserted {count} draft scenario(s). Nothing is served until reviewed.\n"
            )
            return 0
        if args.command == "link":
            return await _link(session, args, candidates)
        reviews = await plan_reviews(session, candidates, read_ledger(), source)
        for problem in reviews.problems:
            sys.stdout.write(f"PROBLEM: {problem}\n")
        sys.stdout.write(
            f"to apply: {len(reviews.apply)} | already applied: {len(reviews.applied)}\n"
        )
        if reviews.problems:
            sys.stdout.write("Nothing written.\n")
            return 1
        if read_only:
            sys.stdout.write("Dry run: nothing written.\n")
            return 1 if args.expect_no_changes and reviews.apply else 0
        count = await apply_reviews(session, candidates, reviews)
        sys.stdout.write(f"Applied {count} decision(s).\n")
        return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    try:
        # Part III and the Part V (Chapter I) extraction: drafts may cite either. Fingerprints
        # are keyed by Article number, so a Part III draft's fingerprint is unchanged.
        part_iii = combined_corpus()
        candidates = (
            read_candidates(part_iii)
            if args.candidates is None
            else read_candidates(part_iii, args.candidates)
        )
        if args.command == "validate":
            for c in candidates.scenarios:
                sys.stdout.write(
                    f"{c.scenario.scenario_key}: ok, review_sha256 {c.review_sha256}\n"
                )
            return 0
        if args.command == "sheet":
            Path(SHEET_PATH).write_text(sheet(candidates, part_iii), encoding="utf-8", newline="\n")
            sys.stdout.write(f"wrote {SHEET_PATH.name}\n")
            return 0
        read_ledger()  # a malformed ledger refuses before any connection
        if url is None:
            if not args.database_url_env:
                raise TargetError("--database-url-env is required")
            write = not (args.dry_run or args.expect_no_changes)
            target = resolve_target(args.database_url_env, args.expect_database, write=write)
            sys.stdout.write(target.describe() + "\n")
            url = target.url
    except (ArtifactError, CandidateError, ScenarioLedgerError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_connected(args, url, candidates))


if __name__ == "__main__":
    raise SystemExit(main())
