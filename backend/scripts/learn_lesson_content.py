"""Learn lessons: validate, and deliver reviewed lessons into their modules (ADR 0013).

Run from ``backend/``, naming the database explicitly for anything that connects::

    python -m scripts.learn_lesson_content validate
    python -m scripts.learn_lesson_content deliver --database-url-env DEMO_DATABASE_URL --dry-run

The candidate file and the Part III extraction are checked before any connection. A write
run is one transaction (the source row locked first); it writes everything planned or
nothing. ``deliver`` writes only what the reviewer's lesson ledger decides, and only into
a module whose objective and body are empty. No tool writes the ledger. The disposable test
database is refused for writes. Exit status: 0 done; 1 refused or a problem (nothing written).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from scripts.learn_lesson.candidates import LessonCandidateError, LessonSet, read_lessons
from scripts.learn_lesson.ledger import LessonLedgerError, read_ledger
from scripts.learn_lesson.store import apply_delivery, plan_delivery, read_source
from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.db import session_scope
from scripts.quiz.target import TargetError, resolve_target


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["validate", "deliver"])
    parser.add_argument("--database-url-env")
    parser.add_argument("--expect-database")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-no-changes", action="store_true")
    return parser.parse_args(argv)


async def _connected(args: argparse.Namespace, url: str, lessons: LessonSet) -> int:
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        source = await read_source(session, lock=not read_only)
        if source is None:
            sys.stdout.write("The approved source row is not loaded: nothing written.\n")
            return 1
        plan = await plan_delivery(session, lessons, read_ledger(), source)
        for problem in plan.problems:
            sys.stdout.write(f"PROBLEM: {problem}\n")
        for note in plan.notes:
            sys.stdout.write(f"note: {note}\n")
        sys.stdout.write(
            f"to apply: {len(plan.apply)} (deliver {len(plan.deliver)}) | "
            f"already applied: {len(plan.applied)}\n"
        )
        if plan.problems:
            sys.stdout.write("Nothing written.\n")
            return 1
        if read_only:
            sys.stdout.write("Dry run: nothing written.\n")
            return 1 if args.expect_no_changes and plan.apply else 0
        count = await apply_delivery(session, lessons, source, plan)
        sys.stdout.write(f"Applied {count} decision(s).\n")
        return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    try:
        lessons = read_lessons(read_artifact())
        if args.command == "validate":
            for c in lessons.lessons:
                sys.stdout.write(f"{c.lesson.lesson_key}: ok, review_sha256 {c.review_sha256}\n")
            return 0
        read_ledger()  # a malformed ledger refuses before any connection
        if url is None:
            if not args.database_url_env:
                raise TargetError("--database-url-env is required")
            write = not (args.dry_run or args.expect_no_changes)
            target = resolve_target(args.database_url_env, args.expect_database, write=write)
            sys.stdout.write(target.describe() + "\n")
            url = target.url
    except (ArtifactError, LessonCandidateError, LessonLedgerError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_connected(args, url, lessons))


if __name__ == "__main__":
    raise SystemExit(main())
