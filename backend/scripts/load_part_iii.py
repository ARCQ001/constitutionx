"""Load the committed Part III extraction as drafts (ADR 0012, A4; REQ-ING-005).

Run from ``backend/`` with ``DATABASE_URL`` set::

    python -m scripts.load_part_iii --dry-run            # plan only; a read-only transaction
    python -m scripts.load_part_iii                      # create the source row, insert drafts
    python -m scripts.load_part_iii --expect-no-changes  # fail if anything would be inserted

Nothing is ever updated or deleted and nothing is marked verified: see
``scripts/part_iii/load.py``. Exit status: 0 done; 1 the extraction failed its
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
from scripts.part_iii.load import apply_load, plan_load


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load the Part III extraction as drafts.")
    parser.add_argument("--dry-run", action="store_true", help="plan only; write nothing")
    parser.add_argument("--expect-no-changes", action="store_true")
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace, url: str) -> int:
    artifact = read_artifact()
    read_only = args.dry_run or args.expect_no_changes
    async with session_scope(url, read_only=read_only) as session:
        plan = await plan_load(session, artifact)
        sys.stdout.write(plan.report())
        if not plan.ok:
            sys.stdout.write("Conflicts: nothing loaded.\n")
            return 1
        if args.expect_no_changes:
            changes = bool(plan.inserts) or plan.source_id is None
            sys.stdout.write("No changes.\n" if not changes else "Changes found.\n")
            return 1 if changes else 0
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        inserted = await apply_load(session, artifact, plan)
    sys.stdout.write(f"Inserted {inserted} draft(s); none verified.\n")
    return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    try:
        return asyncio.run(_run(args, database_url(url)))
    except ArtifactError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
