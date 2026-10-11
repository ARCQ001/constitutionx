"""Check or apply the Learn module review ledger (ADR 0013, A9, A10; addendum R2, R6, R7).

Run from ``backend/``::

    python -m scripts.apply_learn_module_reviews --check    # ledger vs records; no database
    python -m scripts.apply_learn_module_reviews --dry-run  # full plan; read-only
    python -m scripts.apply_learn_module_reviews            # apply every valid decision, or none

Only the designated Content Reviewer's decisions in
``data/processed/reviews/learn_modules.jsonl`` ever verify a module. Both committed
artifacts and the whole ledger are read and checked before any connection; an
absent or empty ledger is a no-op that connects nowhere. An apply is one
transaction that first locks the approved source row ``FOR UPDATE``; one invalid,
stale or inconsistent decision applies none: see ``scripts/part_iii/learn_review.py``.
Exit status: 0 done (or nothing to do); 1 a problem — nothing applied.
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
from scripts.part_iii.learn_artifact import LearnArtifactError, read_learn_artifact
from scripts.part_iii.learn_ledger import (
    LearnLedgerEntry,
    LearnLedgerError,
    ledger_problems,
    read_learn_ledger,
)
from scripts.part_iii.learn_review import (
    apply_learn_reviews,
    plan_learn_reviews,
    read_review_snapshot,
)
from scripts.part_iii.source import LEARN_LEDGER_PATH


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check or apply the Learn module review ledger.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="no database: the ledger alone")
    mode.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    parser.add_argument("--ledger", type=Path, default=LEARN_LEDGER_PATH)
    return parser.parse_args(argv)


async def _apply(
    args: argparse.Namespace, url: str, now: datetime, entries: Sequence[LearnLedgerEntry]
) -> int:
    part_iii, learn = read_artifact(), read_learn_artifact()
    emails = [entry.reviewer_email for entry in entries]
    async with session_scope(url, read_only=args.dry_run) as session:
        snapshot = await read_review_snapshot(session, part_iii, emails, lock=not args.dry_run)
        plan = plan_learn_reviews(snapshot, learn, entries, now)
        sys.stdout.write(plan.report())
        if plan.problems:
            sys.stdout.write("Problems: nothing applied.\n")
            return 1
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        applied = await apply_learn_reviews(session, plan)
    sys.stdout.write(f"Applied {applied} decision(s).\n")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    url: str | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    args = _arguments(argv)
    now = clock()
    try:
        read_artifact()
        learn = read_learn_artifact()
        entries = read_learn_ledger(args.ledger)
    except (ArtifactError, LearnArtifactError, LearnLedgerError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    if args.check:
        problems = ledger_problems(entries, learn, now)
        sys.stdout.write(f"module ledger decisions: {len(entries)}; problems: {len(problems)}\n")
        sys.stdout.writelines(f"  {problem}\n" for problem in problems)
        return 1 if problems else 0
    if not entries:
        sys.stdout.write("module ledger decisions: 0; nothing to apply.\n")
        return 0
    return asyncio.run(_apply(args, database_url(url), now, entries))


if __name__ == "__main__":
    raise SystemExit(main())
