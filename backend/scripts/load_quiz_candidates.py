"""Load the quiz candidates as drafts (ADR 0014; REQ-QZ-001/004).

Run from ``backend/`` after ``scripts.load_part_iii``, naming the database explicitly::

    python -m scripts.load_quiz_candidates --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.load_quiz_candidates --database-url-env DEMO_DATABASE_URL \\
        --expect-database constitutionx_demo
    python -m scripts.load_quiz_candidates --database-url-env DEMO_DATABASE_URL \\
        --expect-no-changes

The Part III extraction and the candidate file are read and checked before any
connection. A write run is one transaction that locks the approved source row, then the
candidate quizzes in id order (``scripts/quiz/load.py``); it inserts the missing draft
quizzes and questions, or nothing. Nothing is updated, deleted, reviewed, verified or
published. Exit status: 0 done; 1 a refused target or artifact, a conflict (nothing
written), or ``--expect-no-changes`` found something to insert.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.db import session_scope
from scripts.quiz.candidates import CANDIDATES_PATH, CandidateError, CandidateSet, read_candidates
from scripts.quiz.load import apply_quiz_load, plan_quiz_load, read_quiz_snapshot
from scripts.quiz.target import TargetError, resolve_target


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load the quiz candidates as drafts.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    mode.add_argument("--expect-no-changes", action="store_true", help="fail if any insert")
    parser.add_argument("--database-url-env", required=True, help="variable holding the URL")
    parser.add_argument("--expect-database", help="the database a write run must reach")
    parser.add_argument("--candidates", type=Path, default=CANDIDATES_PATH)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace, url: str, candidates: CandidateSet) -> int:
    part_iii = read_artifact()
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        snapshot = await read_quiz_snapshot(session, part_iii, candidates, lock=not read_only)
        plan = plan_quiz_load(snapshot, candidates)
        sys.stdout.write(plan.report())
        if not plan.ok:
            sys.stdout.write("Conflicts: nothing written.\n")
            return 1
        if args.expect_no_changes:
            return 1 if plan.question_inserts else 0
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        quizzes, questions = await apply_quiz_load(session, candidates, snapshot, plan)
    sys.stdout.write(f"Inserted {quizzes} draft quiz(zes) and {questions} draft question(s).\n")
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    write = not (args.dry_run or args.expect_no_changes)
    try:
        candidates = read_candidates(read_artifact(), args.candidates)
        if url is None:
            target = resolve_target(args.database_url_env, args.expect_database, write=write)
            sys.stdout.write(target.describe() + "\n")
            url = target.url
    except (ArtifactError, CandidateError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_run(args, url, candidates))


if __name__ == "__main__":
    raise SystemExit(main())
