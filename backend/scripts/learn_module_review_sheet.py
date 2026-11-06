"""Write, or check, the Learn module review sheet (ADR 0013, A9, A10).

Run from ``backend/``::

    python -m scripts.learn_module_review_sheet          # write the sheet
    python -m scripts.learn_module_review_sheet --check  # exit 1 if missing or out of date

The sheet is ``data/processed/reviews/learn_modules_review_sheet.md``.

The sheet is generated from the committed module records and records no
decision. ``--check`` never writes. No database is used.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from scripts.part_iii.learn_artifact import LearnArtifactError, read_learn_artifact
from scripts.part_iii.learn_review_sheet import review_sheet
from scripts.part_iii.source import LEARN_SHEET_PATH

SHEET_PATH = LEARN_SHEET_PATH


def render_sheet() -> str:
    return review_sheet(read_learn_artifact())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the Learn module review sheet.")
    parser.add_argument("--check", action="store_true", help="compare only; write nothing")
    args = parser.parse_args(argv)
    try:
        sheet = render_sheet().encode("utf-8")
    except LearnArtifactError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    if args.check:
        if not SHEET_PATH.exists():
            sys.stdout.write("learn review sheet: MISSING\n")
            return 1
        current = SHEET_PATH.read_bytes() == sheet
        sys.stdout.write(
            "learn review sheet: up to date\n" if current else "learn review sheet: OUT OF DATE\n"
        )
        return 0 if current else 1
    SHEET_PATH.parent.mkdir(parents=True, exist_ok=True)
    SHEET_PATH.write_bytes(sheet)
    sys.stdout.write(f"wrote {SHEET_PATH.name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
