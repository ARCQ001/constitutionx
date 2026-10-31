"""Amendment Act reads — migration 0014 (proposed).

Database access only, and only **served** Acts: ``verified`` and not superseded, so a draft can
never leave this module. Sections and provision links are read only for served Acts. No AI call
is made anywhere here.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.amendment import AmendmentAct, AmendmentActProvision, AmendmentActSection
from app.db.models.content import ContentSource
from app.db.models.enums import ContentType, VerificationStatus
from app.db.models.identity import Bookmark
from app.repositories.constitution_repo import like_pattern


def _served() -> ColumnElement[bool]:
    return (AmendmentAct.verification_status == VerificationStatus.VERIFIED) & (
        AmendmentAct.superseded_by_id.is_(None)
    )


class AmendmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def served_acts(self, language: str) -> Sequence[AmendmentAct]:
        rows = await self._session.scalars(
            select(AmendmentAct)
            .where(_served(), AmendmentAct.language == language)
            .order_by(AmendmentAct.number)
        )
        return rows.all()

    async def section_counts(self, act_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not act_ids:
            return {}
        rows = await self._session.execute(
            select(AmendmentActSection.act_id, func.count())
            .where(AmendmentActSection.act_id.in_(act_ids))
            .group_by(AmendmentActSection.act_id)
        )
        return {act_id: count for act_id, count in rows.all()}

    async def act(self, act_id: uuid.UUID) -> AmendmentAct | None:
        found: AmendmentAct | None = await self._session.scalar(
            select(AmendmentAct).where(AmendmentAct.id == act_id, _served())
        )
        return found

    async def sections(self, act_ids: Sequence[uuid.UUID]) -> Sequence[AmendmentActSection]:
        rows = await self._session.scalars(
            select(AmendmentActSection)
            .where(AmendmentActSection.act_id.in_(act_ids))
            .order_by(AmendmentActSection.act_id, AmendmentActSection.ordinal)
        )
        return rows.all()

    async def provisions(self, section_ids: Sequence[uuid.UUID]) -> Sequence[AmendmentActProvision]:
        if not section_ids:
            return []
        rows = await self._session.scalars(
            select(AmendmentActProvision)
            .where(AmendmentActProvision.section_id.in_(section_ids))
            .order_by(AmendmentActProvision.target_key, AmendmentActProvision.effect)
        )
        return rows.all()

    async def source(self, source_id: uuid.UUID) -> ContentSource | None:
        return await self._session.get(ContentSource, source_id)

    async def search_text(
        self, query: str, language: str, limit: int
    ) -> Sequence[tuple[AmendmentAct, AmendmentActSection | None]]:
        """Acts whose title matches, then sections whose text or heading matches (bounded)."""
        pattern = like_pattern(query)
        titles = await self._session.scalars(
            select(AmendmentAct)
            .where(_served(), AmendmentAct.language == language, AmendmentAct.title.ilike(pattern))
            .order_by(AmendmentAct.number)
            .limit(limit)
        )
        found: list[tuple[AmendmentAct, AmendmentActSection | None]] = [
            (a, None) for a in titles.all()
        ]
        sections = await self._session.execute(
            select(AmendmentAct, AmendmentActSection)
            .join(AmendmentActSection, AmendmentActSection.act_id == AmendmentAct.id)
            .where(
                _served(),
                AmendmentAct.language == language,
                or_(
                    AmendmentActSection.text.ilike(pattern),
                    AmendmentActSection.heading.ilike(pattern),
                ),
            )
            .order_by(AmendmentAct.number, AmendmentActSection.ordinal)
            .limit(limit)
        )
        found += [(a, s) for a, s in sections.all()]
        return found

    async def bookmarks(self, user_id: uuid.UUID) -> Sequence[Bookmark]:
        rows = await self._session.scalars(
            select(Bookmark)
            .where(Bookmark.user_id == user_id, Bookmark.content_type == ContentType.AMENDMENT_ACT)
            .order_by(Bookmark.created_at.desc())
        )
        return rows.all()

    async def bookmark(self, user_id: uuid.UUID, act_id: uuid.UUID) -> Bookmark | None:
        found: Bookmark | None = await self._session.scalar(
            select(Bookmark).where(
                Bookmark.user_id == user_id,
                Bookmark.content_type == ContentType.AMENDMENT_ACT,
                Bookmark.content_id == act_id,
            )
        )
        return found

    async def add_bookmark(self, user_id: uuid.UUID, act_id: uuid.UUID) -> Bookmark:
        row = Bookmark(user_id=user_id, content_type=ContentType.AMENDMENT_ACT, content_id=act_id)
        self._session.add(row)
        await self._session.flush()
        return row

    async def delete_bookmark(self, row: Bookmark) -> None:
        await self._session.delete(row)

    async def commit(self) -> None:
        await self._session.commit()
