"""Check or apply the quiz review ledger, publishing approved quizzes (ADR 0014; REQ-QZ-004).

Run from ``backend/``::

    python -m scripts.apply_quiz_reviews --check     # ledger vs candidates; no database
    python -m scripts.apply_quiz_reviews --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.apply_quiz_reviews --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo

Only the designated Content Reviewer's decisions in
``data/processed/reviews/quiz_questions.jsonl`` ever verify a question or publish a quiz;
no tool writes that file. Every artifact is read and checked before any connection; an
absent or empty ledger is a no-op that connects nowhere. An apply is one transaction (see
``scripts/quiz/review.py``); one invalid, stale or inconsistent decision applies none.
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
from scripts.part_iii.db import session_scope
from scripts.quiz.candidates import CANDIDATES_PATH, CandidateError, CandidateSet, read_candidates
from scripts.quiz.ledger import (
    LEDGER_PATH,
    QuestionDecision,
    QuizDecision,
    QuizLedgerError,
    ledger_problems,
    read_quiz_ledger,
)
from scripts.quiz.review import apply_quiz_reviews, plan_quiz_reviews, read_review_snapshot
from scripts.quiz.target import TargetError, resolve_target


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check or apply the quiz review ledger.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="no database: the ledger alone")
    mode.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    parser.add_argument("--database-url-env", help="variable holding the URL (not for --check)")
    parser.add_argument("--expect-database", help="the database a write run must reach")
    parser.add_argument("--ledger", type=Path, default=LEDGER_PATH)
    parser.add_argument("--candidates", type=Path, default=CANDIDATES_PATH)
    return parser.parse_args(argv)


async def _apply(
    args: argparse.Namespace,
    url: str,
    candidates: CandidateSet,
    entries: Sequence[QuestionDecision | QuizDecision],
    now: datetime,
) -> int:
    part_iii = read_artifact()
    emails = [entry.reviewer_email for entry in entries]
    async with session_scope(url, read_only=args.dry_run) as session:
        snapshot = await read_review_snapshot(
            session, part_iii, candidates, emails, lock=not args.dry_run
        )
        plan = plan_quiz_reviews(snapshot, candidates, entries, now)
        sys.stdout.write(plan.report())
        if plan.problems:
            sys.stdout.write("Problems: nothing applied.\n")
            return 1
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        applied = await apply_quiz_reviews(session, plan)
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
        candidates = read_candidates(read_artifact(), args.candidates)
        entries = read_quiz_ledger(args.ledger)
    except (ArtifactError, CandidateError, QuizLedgerError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    if args.check:
        problems = ledger_problems(entries, candidates, now)
        sys.stdout.write(f"quiz ledger decisions: {len(entries)}; problems: {len(problems)}\n")
        sys.stdout.writelines(f"  {problem}\n" for problem in problems)
        return 1 if problems else 0
    if not entries:
        sys.stdout.write("quiz ledger decisions: 0; nothing to apply.\n")
        return 0
    if url is None:
        if args.database_url_env is None:
            sys.stderr.write("Refused: --database-url-env is required to reach a database\n")
            return 1
        try:
            target = resolve_target(
                args.database_url_env, args.expect_database, write=not args.dry_run
            )
        except TargetError as error:
            sys.stderr.write(f"Refused: {error}\n")
            return 1
        sys.stdout.write(target.describe() + "\n")
        url = target.url
    return asyncio.run(_apply(args, url, candidates, entries, now))


if __name__ == "__main__":
    raise SystemExit(main())
