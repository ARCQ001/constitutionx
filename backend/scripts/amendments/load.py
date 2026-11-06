"""Load the extracted Constitution Amendment Acts as drafts — migration 0014 (proposed).

Each Act becomes one ``amendment_act`` row in ``draft`` with its sections and provision links,
and one ``content_source`` row for the official file it was read from (authority, title, file
fingerprint). Nothing is served until a review verifies it. An Act already present with the
same text is left alone; one present with a different text is a conflict and is never
overwritten (a correction is a new version through review, not a reload).

``--fixture-verify`` marks the inserted drafts verified by the synthetic TEST FIXTURE user, and
refuses unless the database name ends in ``_test``: it exists for the isolated full-corpus
checks, never for the demo.

    python -m scripts.amendments.load --database-url <url> --extraction <amend_extracted.jsonl>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.amendment import AmendmentAct, AmendmentActProvision, AmendmentActSection
from app.db.models.content import ContentReview, ContentSource
from app.db.models.enums import ContentType, ReviewAction, SourceType, VerificationStatus
from app.db.models.identity import User
from scripts.constitution.load import FIXTURE_EMAIL, FIXTURE_NOTE, UNUSABLE_HASH, is_test_database
from scripts.part_iii.db import session_scope

AUTHORITY = "Legislative Department, Ministry of Law and Justice, Government of India"
LICENCE = "Government of India publication (legislative.gov.in); reproduced for study, unaltered."


@dataclass
class Report:
    inserted: list[int] = field(default_factory=list)
    unchanged: list[int] = field(default_factory=list)
    conflicts: list[int] = field(default_factory=list)
    skipped: dict[int, list[str]] = field(default_factory=dict)

    def text(self) -> str:
        return (
            f"inserted as draft: {len(self.inserted)}\nunchanged: {len(self.unchanged)}\n"
            f"conflicts (never overwritten): {self.conflicts}\nskipped: {self.skipped}"
        )


async def load(
    session: AsyncSession, records: list[dict[str, Any]]
) -> tuple[Report, list[AmendmentAct]]:
    report, inserted = Report(), []
    for rec in records:
        number = rec["number"]
        if rec.get("problems") or not rec.get("sections"):
            report.skipped[number] = rec.get("problems") or ["no sections"]
            continue
        current = await session.scalar(
            select(AmendmentAct).where(
                AmendmentAct.number == number,
                AmendmentAct.language == rec["language"],
                AmendmentAct.superseded_by_id.is_(None),
            )
        )
        if current is not None:
            (
                report.unchanged if current.text_sha256 == rec["text_sha256"] else report.conflicts
            ).append(number)
            continue
        source = await session.scalar(
            select(ContentSource).where(
                ContentSource.document == rec["title"], ContentSource.version == rec["file_sha256"]
            )
        )
        if source is None:
            source = ContentSource(
                authority=AUTHORITY,
                document=rec["title"],
                source_type=SourceType.AMENDMENT,
                version=rec["file_sha256"],
                checksum=rec["file_sha256"],
                retrieved_at=datetime.now(UTC),
                licence_note=LICENCE,
            )
            session.add(source)
            await session.flush()
        act = AmendmentAct(
            source_id=source.id,
            number=number,
            year=rec["year"],
            title=rec["title"],
            long_title=rec["long_title"],
            language=rec["language"],
            enacted_text=rec["enacted_text"],
            text_sha256=rec["text_sha256"],
            objects_and_reasons=rec["objects_and_reasons"],
            assent_date=date.fromisoformat(rec["assent_date"]) if rec["assent_date"] else None,
            commencement=rec["commencement"],
            source_url=rec["source_url"],
            file_sha256=rec["file_sha256"],
            file_pages=rec["file_pages"],
            text_method=rec["text_method"],
            verification_status=VerificationStatus.DRAFT,
        )
        session.add(act)
        await session.flush()
        for s in rec["sections"]:
            section = AmendmentActSection(
                act_id=act.id,
                ordinal=s["ordinal"],
                number=s["number"],
                heading=s["heading"],
                text=s["text"],
                text_sha256=s["text_sha256"],
                pdf_page_first=s["pdf_page_first"],
                pdf_page_last=s["pdf_page_last"],
            )
            session.add(section)
            await session.flush()
            for p in s["provisions"]:
                session.add(
                    AmendmentActProvision(
                        section_id=section.id,
                        target_key=p["target_key"],
                        effect=p["effect"],
                        as_printed=p["as_printed"],
                    )
                )
        await session.flush()
        report.inserted.append(number)
        inserted.append(act)
    return report, inserted


async def fixture_verify(session: AsyncSession, acts: list[AmendmentAct]) -> int:
    """Mark this run's drafts verified by the synthetic fixture user (test databases only)."""
    user = await session.scalar(select(User).where(User.email == FIXTURE_EMAIL))
    if user is None:
        user = User(email=FIXTURE_EMAIL, password_hash=UNUSABLE_HASH, display_name="TEST FIXTURE")
        session.add(user)
        await session.flush()
    now = datetime.now(UTC)
    for act in acts:
        act.verification_status = VerificationStatus.VERIFIED
        act.reviewer_id, act.reviewed_at = user.id, now
        session.add(
            ContentReview(
                content_type=ContentType.AMENDMENT_ACT,
                content_id=act.id,
                reviewer_id=user.id,
                action=ReviewAction.APPROVED,
                notes=FIXTURE_NOTE,
            )
        )
    await session.flush()
    return len(acts)


async def run(url: str, records: list[dict[str, Any]], verify: bool) -> int:
    if verify and not is_test_database(url):
        sys.stderr.write("refused: --fixture-verify needs a database whose name ends in _test\n")
        return 2
    async with session_scope(url, read_only=False) as session:
        report, acts = await load(session, records)
        sys.stdout.write(report.text() + "\n")
        if verify:
            sys.stdout.write(f"fixture-verified: {await fixture_verify(session, acts)}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--extraction", type=Path, required=True)
    parser.add_argument("--fixture-verify", action="store_true")
    args = parser.parse_args(argv)
    lines = args.extraction.read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines if line]
    return asyncio.run(run(args.database_url, records, args.fixture_verify))


if __name__ == "__main__":
    raise SystemExit(main())
