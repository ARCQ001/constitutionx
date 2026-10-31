"""Role Play reviewed content: validate, review sheet, load drafts, apply the ledger (ADR 0015).

Run from ``backend/``, naming the database explicitly for anything that connects::

    python -m scripts.role_play_content validate
    python -m scripts.role_play_content sheet            # writes the review sheet
    python -m scripts.role_play_content load --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.role_play_content load --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo
    python -m scripts.role_play_content load --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo --supersede-changed-drafts
    python -m scripts.role_play_content apply --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.role_play_content apply --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo

The candidate file and the Part III extraction are checked before any connection. A write
run is one transaction (the source row locked first); it writes everything planned or
nothing. ``load`` inserts drafts only; with ``--supersede-changed-drafts`` a stored draft that
differs, and that nobody reviewed or played, is kept under a relabelled version and superseded
by the candidate (``scripts/role_play/store.py``). ``apply`` writes only what the reviewer's
ledger decides. No tool writes the ledger. The disposable test database is refused for writes.
Exit status: 0 done; 1 refused, a conflict or problem (nothing written).
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.part_iii.artifact import Artifact, ArtifactError, ExtractedArticle
from scripts.part_iii.db import session_scope
from scripts.part_iii.source import EXPECTED_SHA256, PROCESSED_DIR
from scripts.part_v.artifact import combined_corpus
from scripts.quiz.target import TargetError, resolve_target
from scripts.role_play.candidates import CandidateError, CandidateSet, Scenario, read_candidates
from scripts.role_play.ledger import RolePlayLedgerError, read_ledger
from scripts.role_play.store import (
    apply_load,
    apply_reviews,
    plan_load,
    plan_reviews,
    read_source,
)

SHEET_PATH = PROCESSED_DIR / "reviews" / "role_play_review_sheet.md"


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["validate", "sheet", "load", "apply"])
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
    parser.add_argument("--supersede-changed-drafts", action="store_true")
    return parser.parse_args(argv)


def clause_text(official_text: str, clause: str | None) -> str:
    """The printed paragraphs of one clause: "(2)" and its sub-clauses; the whole body if None.

    "(2)(b)" gives the clause's lead-in and sub-clause (b). Footnotes are left out.
    """
    body = official_text.split("\n---\n", 1)[0].splitlines()
    if clause is None:
        return "\n".join(body)
    top, *sub = re.findall(r"\([^)]+\)", clause)
    start = next(
        (i for i, line in enumerate(body) if re.match(rf"^(\[\^\d+\])?\[?{re.escape(top)}", line)),
        None,
    )
    if start is None:
        start = next(i for i, line in enumerate(body) if top in line)
    end = next(
        (
            i
            for i in range(start + 1, len(body))
            if re.match(r"^(\[\^\d+\])?\[?\(\d+[A-Z]?\)", body[i])
        ),
        len(body),
    )
    lines = body[start:end]
    if sub:
        lines = [lines[0]] + [line for line in lines[1:] if line.startswith(sub[0])]
    return "\n".join(lines)


def sheet(candidates: CandidateSet, part_iii: Artifact) -> str:
    articles = part_iii.by_number()
    out = [
        "# Role Play review sheet",
        "",
        "Generated from `docs/content-review/role_play_candidates.json`. Review each scenario",
        "with the cited pages of the approved PDF open (SHA-256 "
        f"`{EXPECTED_SHA256[:16]}…`). Record a decision only in",
        "`backend/data/processed/reviews/role_play.jsonl`; nothing here is a decision.",
        "",
    ]
    for candidate in candidates.scenarios:
        out += _scenario_section(candidate.scenario, candidate.review_sha256, articles)
    return "\n".join(out) + "\n"


def _scenario_section(
    s: Scenario, fingerprint: str, articles: Mapping[str, ExtractedArticle]
) -> list[str]:
    nodes = {n.key: n for n in s.nodes}
    out = [
        f"## {s.title} (`{s.scenario_key}`, version {s.version})",
        "",
        f"- review_sha256: `{fingerprint}`",
        f"- origin: {s.origin} (drafted by the coding agent; the agent cannot approve it)",
        f"- Role: **{s.role.name}** — {s.role.description}",
        f"- Basis: {s.role.constitutional_basis}",
        f"- Scenario: {s.description}",
        "",
    ]
    for node in s.nodes:
        out.append(f"### Situation `{node.key}`{' (end)' if node.terminal else ''}")
        out += ["", node.situation, ""]
        for o in sorted((o for o in s.options if o.node == node.key), key=lambda o: o.order):
            refs = "; ".join(
                f"Art. {r.article_number}{r.clause or ''}, "
                f"PDF p. {r.pdf_page} (derived reference p. {r.printed_page})"
                for r in o.outcome.references
            )
            out += [
                f"- **{o.title}** — {o.action}",
                f"  - {o.outcome.status.upper()}, score {o.outcome.score_delta:+d}, "
                f"next → `{nodes[o.outcome.next].key}`",
                f"  - Explanation: {o.outcome.explanation}",
                f"  - Consequence: {o.outcome.consequence}",
                f"  - Sources: {refs}",
            ]
        out.append("")
    out += ["### Cited text (as committed in the Part III extraction)", ""]
    cited = sorted(
        {(r.article_number, r.clause) for o in s.options for r in o.outcome.references},
        key=lambda x: (x[0], x[1] or ""),
    )
    for number, clause in cited:
        article = articles[number]
        text = clause_text(article.official_text, clause)
        out += [
            f"**Article {number}{clause or ''}**",
            "",
            *[f"> {line}" for line in text.splitlines()],
            "",
        ]
    out += [
        "Checks for an approval (all must be true): situations_fair_and_neutral, "
        "outcomes_match_cited_clauses, citations_and_pages_correct, nothing_reads_as_legal_advice.",
        "",
    ]
    return out


def _profile_gate(candidates: CandidateSet, pending: Sequence[Any]) -> list[str]:
    """ADR 0018: approving a scenario never approves its role's profile."""
    from scripts.role_profile import ledger as profile_ledger
    from scripts.role_profile.candidates import read_profiles

    by_key = candidates.by_key()
    roles = {
        e.scenario_key: by_key[e.scenario_key].scenario.role.name
        for e in pending
        if e.decision == "approved" and e.scenario_key in by_key
    }
    profiles = read_profiles(combined_corpus())
    entries = profile_ledger.read_ledger()
    return profile_ledger.profile_problems(roles, entries, profiles)


async def _connected(args: argparse.Namespace, url: str, candidates: CandidateSet) -> int:
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        source = await read_source(session, lock=not read_only)
        if source is None:
            sys.stdout.write("The approved source row is not loaded: nothing written.\n")
            return 1
        if args.command == "load":
            plan = await plan_load(
                session, candidates, source, supersede_drafts=args.supersede_changed_drafts
            )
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
        reviews = await plan_reviews(session, candidates, read_ledger(), source)
        reviews.problems += _profile_gate(candidates, reviews.apply)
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
    except (ArtifactError, CandidateError, RolePlayLedgerError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_connected(args, url, candidates))


if __name__ == "__main__":
    raise SystemExit(main())
