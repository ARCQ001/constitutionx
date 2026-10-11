"""CI stage 12 — the loaded Learn modules (ADR 0013, A7–A10; addendum R1–R7).

Run from ``backend/``::

    python -m scripts.validate_learn_modules --artifact-only  # no database
    python -m scripts.validate_learn_modules                  # with DATABASE_URL; read-only

``--artifact-only`` checks the committed Part III and Learn records and the
module ledger, and connects nowhere. Without it, after
``scripts.load_learn_modules``, the database is checked in a read-only
transaction: the modules and their 27 relations exactly as committed, every
review state one the ledger explains, and no verified module linking an
Article that is not verified and unsuperseded (R3). Nothing is ever written.
Exit status 0 means valid; 1 lists each problem by module, Article or line
number and rule — never by content.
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
from scripts.part_iii.learn_artifact import LearnArtifact, LearnArtifactError, read_learn_artifact
from scripts.part_iii.learn_checks import learn_database_problems
from scripts.part_iii.learn_ledger import (
    LearnLedgerEntry,
    LearnLedgerError,
    ledger_problems,
    read_learn_ledger,
)
from scripts.part_iii.learn_review import read_review_snapshot
from scripts.part_iii.source import LEARN_LEDGER_PATH


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate the loaded Learn modules.")
    parser.add_argument(
        "--artifact-only", action="store_true", help="the committed records and ledger; no database"
    )
    parser.add_argument("--ledger", type=Path, default=LEARN_LEDGER_PATH)
    return parser.parse_args(argv)


def _report(problems: Sequence[str], ok: str) -> int:
    sys.stdout.write(f"OK: {ok}\n" if not problems else f"FAILED: {len(problems)}\n")
    sys.stdout.writelines(f"  {problem}\n" for problem in problems)
    return 1 if problems else 0


async def _database(
    url: str, learn: LearnArtifact, entries: Sequence[LearnLedgerEntry], now: datetime
) -> int:
    part_iii = read_artifact()
    emails = [entry.reviewer_email for entry in entries]
    async with session_scope(url, read_only=True) as session:
        snapshot = await read_review_snapshot(session, part_iii, emails, lock=False)
    return _report(learn_database_problems(snapshot, learn, entries, now), "Learn modules valid")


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
    if args.artifact_only:
        problems = [f"ledger: {problem}" for problem in ledger_problems(entries, learn, now)]
        return _report(problems, "Learn records and module ledger valid")
    return asyncio.run(_database(database_url(url), learn, entries, now))


if __name__ == "__main__":
    raise SystemExit(main())
