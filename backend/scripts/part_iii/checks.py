"""Stage 12 checks on a loaded database (ADR 0012, A4 step 5; REQ-CNT-009/010).

After the loader has run, the database must hold exactly what the committed
extraction holds:

- the approved ``content_source`` row, every value as approved (A1);
- the 30 Part III Articles for it, each identical to its extracted record
  and in the REQ-CNT-010 form, with no explanation or key points (A2);
- every ``verified`` Article with a reviewer and a review time, and an
  ``approved`` review by that reviewer bound to the stored text's fingerprint
  (REQ-CNT-009, OA17) — so no Article is verified except through the ledger.
"""

from __future__ import annotations

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentReview
from app.db.models.enums import ContentType, ReviewAction, VerificationStatus
from scripts.part_iii.artifact import Artifact
from scripts.part_iii.grammar import text_problems
from scripts.part_iii.load import find_source, matches, source_conflicts, stored_articles
from scripts.part_iii.review import text_sha256


async def _verified_problems(session: AsyncSession, row: Article) -> list[str]:
    if row.reviewer_id is None or row.reviewed_at is None:
        return ["verified without a reviewer and a review time (REQ-CNT-009)"]
    approval = select(
        exists().where(
            ContentReview.content_type == ContentType.ARTICLE,
            ContentReview.content_id == row.id,
            ContentReview.action == ReviewAction.APPROVED,
            ContentReview.reviewer_id == row.reviewer_id,
            ContentReview.notes.contains(f"text_sha256={text_sha256(row.official_text)}"),
        )
    )
    if not await session.scalar(approval):
        return ["verified without an approval bound to its text (OA17)"]
    return []


async def database_problems(session: AsyncSession, artifact: Artifact) -> list[str]:
    source = await find_source(session)
    if source is None:
        return ["the Part III source row is not loaded"]
    problems = [f"source: {conflict}" for conflict in source_conflicts(source)]
    rows = await stored_articles(session, source.id)
    expected = artifact.by_number()
    problems += [f"Article {number}: not loaded" for number in expected if number not in rows]
    problems += [
        f"Article {number}: not in the extraction" for number in sorted(set(rows) - set(expected))
    ]
    for number, article in expected.items():  # extraction order: a deterministic report
        row = rows.get(number)
        if row is None:
            continue
        found = [] if matches(row, article) else ["differs from its extracted record"]
        found += text_problems(row.official_text or "")
        if row.verification_status is VerificationStatus.VERIFIED:
            found += await _verified_problems(session, row)
        problems += [f"Article {number}: {problem}" for problem in found]
    return problems
