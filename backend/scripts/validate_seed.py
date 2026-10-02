"""CI stage 12 — seed and content validation (§38; ADR 0010, P3-D12).

Run from ``backend/`` against a migrated database::

    python scripts/validate_seed.py

The database comes from ``DATABASE_URL`` alone, through the database-only
settings (ADR 0011, D9), failing fast by name when missing. Exit status 0 means
no violation; 1 means at least one, listed by table, row id and rule — never by
content.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import load_database_settings_or_exit
from app.db.seed_validation import format_report, validate


async def main() -> int:
    settings = load_database_settings_or_exit()
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            report = await validate(connection)
    finally:
        await engine.dispose()
    sys.stdout.write(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
