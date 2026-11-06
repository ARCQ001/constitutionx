"""The approved Part III source and where its processed files live (ADR 0012, A1; OA4, OA5, OA15).

No third-party import: the loader, the review ledger and the stage 12 checks
use these values on a CI job that installs no extraction dependency.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

#: The approved PDF (A1). Every tool refuses any other file.
EXPECTED_SHA256 = "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b"

PROCESSED_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"
OUTPUT_NAME = "part_iii_articles.jsonl"
MANIFEST_NAME = "manifest.json"
MANIFEST_KEY = "part_iii_articles"
LEARN_OUTPUT_NAME = "learn_modules.jsonl"
LEARN_MANIFEST_KEY = "learn_modules"
LEDGER_PATH = PROCESSED_DIR / "reviews" / "part_iii.jsonl"
LEARN_LEDGER_PATH = PROCESSED_DIR / "reviews" / "learn_modules.jsonl"
LEARN_SHEET_PATH = PROCESSED_DIR / "reviews" / "learn_modules_review_sheet.md"

SOURCE = {
    "authority": "Government of India, Ministry of Law and Justice, Legislative Department",
    "document": "The Constitution of India",
    "citation": "The Constitution of India [As on 1st May, 2026] 2026",
    "version": "2026-05-01",
    "effective_date": "2026-05-01",
}

#: The ``content_source`` row exactly as ADR 0012 records it (OA15); ``retrieved_at`` stays NULL.
LICENCE_NOTE = (
    "Approved by the project owner on 2026-10-02 (ADR 0012) as the authoritative source for "
    "ConstitutionX: Government of India, Ministry of Law and Justice, Legislative Department, "
    "The Constitution of India [As on 1st May, 2026] 2026. Extracted text may be committed, "
    "stored and served within the project. The source PDF is not redistributed and is not "
    "committed to git."
)
SOURCE_ROW: dict[str, object] = {
    "authority": SOURCE["authority"],
    "document": SOURCE["document"],
    "version": SOURCE["version"],
    "effective_date": date.fromisoformat(SOURCE["effective_date"]),
    "retrieved_at": None,
    "checksum": f"sha256:{EXPECTED_SHA256}",
    "licence_note": LICENCE_NOTE,
}
