"""Part V (Chapter I) source text: load drafts and apply the review ledger.

Run from ``backend/``, naming the database explicitly::

    python -m scripts.part_v_content load --database-url-env DEMO_DATABASE_URL --dry-run
    python -m scripts.part_v_content review --database-url-env DEMO_DATABASE_URL --dry-run

The extraction is checked before any connection. A write run is one transaction; it writes
everything planned or nothing. ``load`` inserts drafts only (the Part III source row must
already be loaded); ``review`` writes only what ``data/processed/reviews/part_v.jsonl`` decides.
No tool writes the ledger. The disposable test database is refused for writes.
Exit status: 0 done; 1 refused, a conflict or a problem (nothing written).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from scripts.part_iii.artifact import Artifact, ArtifactError
from scripts.part_iii.db import session_scope
from scripts.part_iii.ledger import LedgerError, read_ledger
from scripts.part_iii.review import apply_reviews, plan_reviews
from scripts.part_v.artifact import read_part_v_artifact
from scripts.part_v.load import LEDGER_PATH, apply_load, plan_load
from scripts.quiz.target import TargetError, resolve_target


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["load", "review"])
    parser.add_argument("--database-url-env")
    parser.add_argument("--expect-database")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


async def _connected(args: argparse.Namespace, url: str, artifact: Artifact) -> int:
    async with session_scope(url, read_only=args.dry_run) as session:
        if args.command == "load":
            plan = await plan_load(session, artifact)
            sys.stdout.write(plan.report())
            if not plan.ok:
                sys.stdout.write("Nothing written.\n")
                return 1
            if args.dry_run:
                sys.stdout.write("Dry run: nothing written.\n")
                return 0
            sys.stdout.write(f"Inserted {await apply_load(session, artifact, plan)} draft(s).\n")
            return 0
        reviews = await plan_reviews(session, artifact, read_ledger(LEDGER_PATH), datetime.now(UTC))
        sys.stdout.write(reviews.report())
        if reviews.problems:
            return 1
        if args.dry_run:
            sys.stdout.write("Dry run: nothing written.\n")
            return 0
        applied = await apply_reviews(session, reviews, ledger_name="Part V")
        sys.stdout.write(f"Applied {applied} decision(s).\n")
        return 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    args = _arguments(argv)
    try:
        artifact = read_part_v_artifact()
        read_ledger(LEDGER_PATH)
        if url is None:
            if not args.database_url_env:
                raise TargetError("--database-url-env is required")
            target = resolve_target(
                args.database_url_env, args.expect_database, write=not args.dry_run
            )
            sys.stdout.write(target.describe() + "\n")
            url = target.url
    except (ArtifactError, LedgerError, TargetError) as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    return asyncio.run(_connected(args, url, artifact))


if __name__ == "__main__":
    raise SystemExit(main())
