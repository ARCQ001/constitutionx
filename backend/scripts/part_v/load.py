"""Loading the Part V extraction as drafts, and applying its review ledger.

**Load** mirrors the Part III loader (``scripts.part_iii.load``) for ``part = "V"``: the
approved ``content_source`` row must already exist with every approved value (the Part III
load creates it; this loader never does); each extracted Article absent for that source is
inserted as a ``draft`` exactly as extracted; one stored identically is left alone; one that
differs in any way, whatever its status, is a conflict and nothing is written. Rows are never
updated or deleted. Being loaded is not being verified.

**Review** reuses the Part III ledger and review code unchanged (per-Article decisions bound
to the Article's text fingerprint and the approved PDF), against the Part V extraction and its
own ledger, ``backend/data/processed/reviews/part_v.jsonl``. No tool writes the ledger.

The ledger field ``printed_pages`` holds the extraction's page reference: for Part V (as for
Part III) the PDF prints no page numbers, so it is PDF page − 31, a derived reference (ADR 0018).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article
from app.db.models.enums import VerificationStatus
from scripts.part_iii.artifact import Artifact, ExtractedArticle
from scripts.part_iii.load import find_source, source_conflicts, stored_articles
from scripts.part_iii.source import PROCESSED_DIR

PART = "V"
LEDGER_PATH = PROCESSED_DIR / "reviews" / "part_v.jsonl"


class PartVLoadError(Exception):
    """The load would conflict with what is stored; nothing is written."""


@dataclass(frozen=True, slots=True)
class PartVPlan:
    source_id: uuid.UUID | None
    source_conflicts: tuple[str, ...]
    inserts: tuple[str, ...]
    unchanged: tuple[str, ...]
    conflicts: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.source_id is not None and not self.source_conflicts and not self.conflicts

    def report(self) -> str:
        lines = [
            f"source: {'MISSING (load Part III first)' if self.source_id is None else 'present'}",
            f"insert as draft: {len(self.inserts)} {list(self.inserts)}",
            f"unchanged: {len(self.unchanged)}",
            f"conflicts (never overwritten): {len(self.conflicts)} {list(self.conflicts)}",
        ]
        lines += [f"source conflict: {item}" for item in self.source_conflicts]
        return "\n".join(lines) + "\n"


def matches(row: Article, article: ExtractedArticle) -> bool:
    return (
        row.title == article.title
        and row.official_text == article.official_text
        and row.part == PART
        and row.chapter is None
        and row.simplified_explanation is None
        and row.key_points is None
    )


async def plan_load(session: AsyncSession, artifact: Artifact) -> PartVPlan:
    source = await find_source(session)
    rows = {} if source is None else await stored_articles(session, source.id)
    inserts, unchanged, conflicts = [], [], []
    for article in artifact.articles:
        row = rows.get(article.number)
        if row is None:
            inserts.append(article.number)
        elif matches(row, article):
            unchanged.append(article.number)
        else:
            conflicts.append(f"{article.number} ({row.verification_status.value})")
    return PartVPlan(
        source_id=None if source is None else source.id,
        source_conflicts=() if source is None else tuple(source_conflicts(source)),
        inserts=tuple(inserts),
        unchanged=tuple(unchanged),
        conflicts=tuple(conflicts),
    )


async def apply_load(session: AsyncSession, artifact: Artifact, plan: PartVPlan) -> int:
    """Insert the planned drafts in the caller's transaction; how many were inserted."""
    if not plan.ok or plan.source_id is None:
        raise PartVLoadError(plan.report())
    session.add_all(
        Article(
            number=a.number,
            part=PART,
            chapter=None,
            title=a.title,
            official_text=a.official_text,
            simplified_explanation=None,
            key_points=None,
            source_id=plan.source_id,
            verification_status=VerificationStatus.DRAFT,
            reviewer_id=None,
            reviewed_at=None,
        )
        for a in artifact.articles
        if a.number in plan.inserts
    )
    await session.flush()
    return len(plan.inserts)
