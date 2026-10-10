"""Loading the Part III extraction as drafts (ADR 0012, A1, A4; REQ-CNT-002/005/007).

The loader **plans** with reads only, then **applies** with inserts only:

- The ``content_source`` row is found by ``(document, version)``. If it is
  absent it is created with the approved values and licence note (A1, OA15);
  if it is present every value must already match, or nothing is loaded.
- Each extracted Article is found by ``(number, source)``. An absent one is
  inserted at ``draft``, its text exactly as extracted (REQ-CNT-004: nothing
  enters any other way). A present one that is identical is left alone. A
  present one that differs in any way — whatever its status, ``verified``
  included — is a **conflict**: nothing at all is loaded, and no row is ever
  updated (REQ-CNT-005). A new text for a verified Article needs a new source
  version and supersession, which is not this command's job.
- Rows for the source whose number the extraction does not have are reported,
  never deleted.

So a second run changes nothing, and no run ever touches a reviewed row.
Plain-language explanations and key points stay NULL (A2).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentSource
from app.db.models.enums import SourceType, VerificationStatus
from scripts.part_iii.artifact import Artifact, ExtractedArticle
from scripts.part_iii.source import SOURCE_ROW

PART = "III"
SOURCE_TYPE = SourceType.CONSTITUTION


class LoadError(Exception):
    """The load would conflict with what is stored; nothing is written."""


@dataclass(frozen=True, slots=True)
class LoadPlan:
    """What a load would do, worked out from reads alone."""

    source_id: uuid.UUID | None
    source_conflicts: tuple[str, ...]
    inserts: tuple[str, ...]
    unchanged: tuple[str, ...]
    conflicts: tuple[str, ...]
    unknown: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.source_conflicts and not self.conflicts

    def report(self) -> str:
        lines = [
            f"source: {'create' if self.source_id is None else 'present'}",
            f"insert as draft: {len(self.inserts)} {list(self.inserts)}",
            f"unchanged: {len(self.unchanged)}",
            f"conflicts (never overwritten): {len(self.conflicts)} {list(self.conflicts)}",
            f"stored but not extracted (kept): {len(self.unknown)} {list(self.unknown)}",
        ]
        lines += [f"source conflict: {item}" for item in self.source_conflicts]
        return "\n".join(lines) + "\n"


async def find_source(session: AsyncSession) -> ContentSource | None:
    statement = select(ContentSource).where(
        ContentSource.document == SOURCE_ROW["document"],
        ContentSource.version == SOURCE_ROW["version"],
    )
    return (await session.execute(statement)).scalar_one_or_none()


def source_conflicts(source: ContentSource) -> list[str]:
    """Every stored value that is not the approved one (A1)."""
    expected = {**SOURCE_ROW, "source_type": SOURCE_TYPE, "supersedes_id": None}
    return [
        f"{name} differs from the approved value"
        for name, value in expected.items()
        if getattr(source, name) != value
    ]


async def stored_articles(session: AsyncSession, source_id: uuid.UUID) -> dict[str, Article]:
    rows = await session.execute(select(Article).where(Article.source_id == source_id))
    return {row.number: row for row in rows.scalars()}


def matches(row: Article, article: ExtractedArticle) -> bool:
    """The stored row is exactly the extracted record, with nothing added (A2)."""
    return (
        row.title == article.title
        and row.official_text == article.official_text
        and row.part == PART
        and row.chapter is None
        and row.simplified_explanation is None
        and row.key_points is None
    )


async def plan_load(session: AsyncSession, artifact: Artifact) -> LoadPlan:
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
    extracted = {article.number for article in artifact.articles}
    return LoadPlan(
        source_id=None if source is None else source.id,
        source_conflicts=() if source is None else tuple(source_conflicts(source)),
        inserts=tuple(inserts),
        unchanged=tuple(unchanged),
        conflicts=tuple(conflicts),
        unknown=tuple(sorted(set(rows) - extracted)),
    )


def draft(article: ExtractedArticle, source_id: uuid.UUID) -> Article:
    return Article(
        number=article.number,
        part=PART,
        chapter=None,
        title=article.title,
        official_text=article.official_text,
        simplified_explanation=None,
        key_points=None,
        source_id=source_id,
        verification_status=VerificationStatus.DRAFT,
        reviewer_id=None,
        reviewed_at=None,
    )


async def apply_load(session: AsyncSession, artifact: Artifact, plan: LoadPlan) -> int:
    """Carry out ``plan`` inside the caller's transaction; the number of drafts inserted."""
    if not plan.ok:
        raise LoadError(plan.report())
    source_id = plan.source_id
    if source_id is None:
        source = ContentSource(source_type=SOURCE_TYPE, **SOURCE_ROW)
        session.add(source)
        await session.flush()
        source_id = source.id
    wanted: Sequence[str] = plan.inserts
    session.add_all(
        draft(article, source_id) for article in artifact.articles if article.number in wanted
    )
    await session.flush()
    return len(wanted)
