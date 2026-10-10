"""Write, or check, the Part III review sheet (ADR 0012, A5).

Run from ``backend/``::

    python -m scripts.part_iii_review_sheet          # write reviews/part_iii_review_sheet.md
    python -m scripts.part_iii_review_sheet --check  # exit 1 if the sheet is out of date

The sheet is generated from the committed extraction and records no decision.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.part_iii.review_sheet import review_sheet
from scripts.part_iii.source import MANIFEST_KEY, MANIFEST_NAME, PROCESSED_DIR

SHEET_PATH = PROCESSED_DIR / "reviews" / "part_iii_review_sheet.md"


def render_sheet() -> str:
    manifest = json.loads((PROCESSED_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    return review_sheet(read_artifact(), manifest[MANIFEST_KEY]["anomalies"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the Part III review sheet.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        sheet = render_sheet().encode("utf-8")
    except ArtifactError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    if args.check:
        current = SHEET_PATH.read_bytes() if SHEET_PATH.exists() else b""
        sys.stdout.write(
            "review sheet: up to date\n" if current == sheet else "review sheet: OUT OF DATE\n"
        )
        return 0 if current == sheet else 1
    SHEET_PATH.parent.mkdir(parents=True, exist_ok=True)
    SHEET_PATH.write_bytes(sheet)
    sys.stdout.write(f"wrote {SHEET_PATH.name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
