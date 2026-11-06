"""Load the committed Learn module records as drafts (ADR 0013, P4; addendum R1, R5, R6).

Run from ``backend/`` with ``DATABASE_URL`` set, after ``scripts.load_part_iii``::

    python -m scripts.load_learn_modules --dry-run            # plan only; read-only
    python -m scripts.load_learn_modules                      # insert drafts and relations
    python -m scripts.load_learn_modules --expect-no-changes  # read-only; fail if any insert

Both committed artifacts are read and checked before any connection is made. A
write run is one transaction that first locks the approved source row
``FOR UPDATE``; it inserts the missing draft modules with their relations, or
nothing. Nothing is updated, deleted, reviewed or verified: see
``scripts/part_iii/learn_load.py``. Exit status: 0 done; 1 an artifact failed its
checks, the load would conflict with stored rows (nothing written), or
``--expect-no-changes`` found something to insert.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.db import database_url, session_scope
from scripts.part_iii.learn_artifact import LearnArtifactError, read_learn_artifact
from scripts.part_iii.learn_load import apply_learn_load, plan_learn_load, read_snapshot


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load the Learn module records as drafts.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    mode.add_argument("--expect-no-changes", action="store_true", help="fail if any insert")
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace, url: str) -> int:
    part_iii, learn = read_artifact(), read_learn_artifact()
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        snapshot = await read_snapshot(session, part_iii, lock=not read_only)
        plan = plan_learn_load(snapshot, learn)
        sys.stdout.write(plan.report())
        if not plan.ok:
            sys.stdout.write("Conflicts: nothing loaded.\n")
            return 1
        if args.expect_no_changes:
            sys.stdout.write("No changes.\n" if not plan.inserts else "Changes found.\n")
            return 1 if plan.inserts else 0
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        modules, relations = await apply_learn_load(session, learn, plan)
    sys.stdout.write(
        f"Inserted {modules} draft module(s) and {relations} relation(s); none verified.\n"
    )
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    try:
        read_artifact()
        read_learn_artifact()
    except (ArtifactError, LearnArtifactError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_run(args, database_url(url)))


if __name__ == "__main__":
    raise SystemExit(main())
