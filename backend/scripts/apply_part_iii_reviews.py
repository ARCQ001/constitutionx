"""Check or apply the Part III review ledger (ADR 0012, A5; REQ-CNT-011).

Run from ``backend/``::

    python -m scripts.apply_part_iii_reviews --check    # ledger vs extraction; no database
    python -m scripts.apply_part_iii_reviews --dry-run  # full plan incl. accounts; read-only
    python -m scripts.apply_part_iii_reviews            # apply every valid decision, or none

Only the Content Reviewer's decisions in ``data/processed/reviews/part_iii.jsonl``
ever verify an Article; one invalid or stale decision applies none. Exit
status: 0 done (or nothing to do); 1 the ledger or the extraction has a
problem — nothing applied.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.db import database_url, session_scope
from scripts.part_iii.ledger import LedgerError, ledger_problems, read_ledger
from scripts.part_iii.review import apply_reviews, plan_reviews
from scripts.part_iii.source import LEDGER_PATH


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check or apply the Part III review ledger.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="no database: the ledger alone")
    mode.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    parser.add_argument("--ledger", type=Path, default=LEDGER_PATH)
    return parser.parse_args(argv)


async def _apply(args: argparse.Namespace, url: str, now: datetime) -> int:
    artifact, entries = read_artifact(), read_ledger(args.ledger)
    async with session_scope(url, read_only=args.dry_run) as session:
        plan = await plan_reviews(session, artifact, entries, now)
        sys.stdout.write(plan.report())
        if plan.problems:
            sys.stdout.write("Problems: nothing applied.\n")
            return 1
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        applied = await apply_reviews(session, plan)
    sys.stdout.write(f"Applied {applied} decision(s).\n")
    return 0


def _check(args: argparse.Namespace, now: datetime) -> int:
    entries = read_ledger(args.ledger)
    problems = ledger_problems(entries, read_artifact(), now)
    sys.stdout.write(f"ledger decisions: {len(entries)}; problems: {len(problems)}\n")
    sys.stdout.writelines(f"  {problem}\n" for problem in problems)
    return 1 if problems else 0


def main(
    argv: Sequence[str] | None = None,
    *,
    url: str | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    args = _arguments(argv)
    try:
        if args.check:
            return _check(args, clock())
        return asyncio.run(_apply(args, database_url(url), clock()))
    except (ArtifactError, LedgerError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
