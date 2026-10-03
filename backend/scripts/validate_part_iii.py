"""CI stage 12 — the loaded Part III content (ADR 0012, A4 step 5; REQ-CNT-009/010).

Run from ``backend/`` after ``scripts.load_part_iii``, with ``DATABASE_URL`` set::

    python -m scripts.validate_part_iii

Read-only. Exit status 0 means the database holds exactly the committed
extraction and no Article is verified without an approval bound to its text;
1 lists each problem by Article number and rule — never by content.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Sequence

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.checks import database_problems
from scripts.part_iii.db import database_url, session_scope


async def _run(url: str) -> int:
    artifact = read_artifact()
    async with session_scope(url, read_only=True) as session:
        problems = await database_problems(session, artifact)
    sys.stdout.write(
        "OK: Part III content valid\n" if not problems else f"FAILED: {len(problems)}\n"
    )
    sys.stdout.writelines(f"  {problem}\n" for problem in problems)
    return 1 if problems else 0


def main(argv: Sequence[str] | None = None, *, url: str | None = None) -> int:
    del argv
    try:
        return asyncio.run(_run(database_url(url)))
    except ArtifactError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
