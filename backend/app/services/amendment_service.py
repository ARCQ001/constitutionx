"""Constitution Amendment Acts for Learn — migration 0014 (proposed).

Reads only served Acts (the repository filters drafts out), in number order, with their
sections and provision links. Search puts an exact Act number first ("44" or "44th" finds the
Forty-fourth Amendment before any text match), then titles, then section text. No AI call.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict

from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, ErrorCode
from app.db.models.amendment import AmendmentAct, AmendmentActSection
from app.repositories.amendment_repo import AmendmentRepository
from app.schemas.amendment import (
    ActBookmarkOut,
    ActDetail,
    ActHit,
    ActList,
    ActNeighbour,
    ActOfflinePack,
    ActSearchResults,
    ActSection,
    ActSource,
    ActSummary,
    ProvisionLink,
)
from app.services.constitution_service import _snippet

LANGUAGE = "en"
SEARCH_LIMIT = 40
_NUMBER = re.compile(r"^\s*(?:act\s+)?(\d{1,3})(?:st|nd|rd|th)?(?:\s+amendment)?\s*$", re.I)


def act_number(query: str) -> int | None:
    """``"44"``, ``"44th"``, ``"44th amendment"`` → 44; ``None`` otherwise."""
    match = _NUMBER.match(query)
    return None if match is None else int(match.group(1))


class AmendmentService:
    def __init__(self, repo: AmendmentRepository) -> None:
        self._repo = repo

    async def _summaries(self, acts: list[AmendmentAct]) -> list[ActSummary]:
        counts = await self._repo.section_counts([a.id for a in acts])
        return [
            ActSummary(
                id=a.id, number=a.number, year=a.year, title=a.title, sections=counts.get(a.id, 0)
            )
            for a in acts
        ]

    async def acts(self) -> ActList:
        return ActList(acts=await self._summaries(list(await self._repo.served_acts(LANGUAGE))))

    async def _details(
        self, acts: list[AmendmentAct], neighbours: list[AmendmentAct]
    ) -> list[ActDetail]:
        sections = await self._repo.sections([a.id for a in acts])
        links = await self._repo.provisions([s.id for s in sections])
        by_section: dict[uuid.UUID, list[ProvisionLink]] = defaultdict(list)
        for link in links:
            by_section[link.section_id].append(
                ProvisionLink(
                    target_key=link.target_key, effect=link.effect, as_printed=link.as_printed
                )
            )
        by_act: dict[uuid.UUID, list[AmendmentActSection]] = defaultdict(list)
        for s in sections:
            by_act[s.act_id].append(s)
        order = [a.id for a in neighbours]
        out = []
        for act in acts:
            source = await self._repo.source(act.source_id)
            at = order.index(act.id)
            prev = neighbours[at - 1] if at > 0 else None
            nxt = neighbours[at + 1] if at + 1 < len(neighbours) else None
            out.append(
                ActDetail(
                    id=act.id,
                    number=act.number,
                    year=act.year,
                    title=act.title,
                    long_title=act.long_title,
                    language=act.language,
                    enacted_text=act.enacted_text,
                    text_sha256=act.text_sha256,
                    objects_and_reasons=act.objects_and_reasons,
                    assent_date=act.assent_date,
                    commencement=act.commencement,
                    source=ActSource(
                        authority=source.authority if source else "",
                        url=act.source_url,
                        file_sha256=act.file_sha256,
                        file_pages=act.file_pages,
                        text_method=act.text_method,
                    ),
                    sections=[
                        ActSection(
                            id=s.id,
                            ordinal=s.ordinal,
                            number=s.number,
                            heading=s.heading,
                            text=s.text,
                            pdf_pages=[s.pdf_page_first, s.pdf_page_last],
                            provisions=by_section.get(s.id, []),
                        )
                        for s in by_act.get(act.id, [])
                    ],
                    previous=ActNeighbour(id=prev.id, number=prev.number, title=prev.title)
                    if prev
                    else None,
                    next=ActNeighbour(id=nxt.id, number=nxt.number, title=nxt.title)
                    if nxt
                    else None,
                )
            )
        return out

    async def act(self, act_id: uuid.UUID) -> ActDetail:
        act = await self._repo.act(act_id)
        if act is None or act.language != LANGUAGE:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        served = list(await self._repo.served_acts(LANGUAGE))
        return (await self._details([act], served))[0]

    async def offline_pack(self) -> ActOfflinePack:
        served = list(await self._repo.served_acts(LANGUAGE))
        return ActOfflinePack(acts=await self._details(served, served))

    async def search(self, query: str) -> ActSearchResults:
        served = list(await self._repo.served_acts(LANGUAGE))
        summaries = {s.id: s for s in await self._summaries(served)}
        hits: list[ActHit] = []
        seen: set[tuple[uuid.UUID, str | None]] = set()
        number = act_number(query)
        if number is not None:
            for act in served:
                if act.number == number:
                    hits.append(
                        ActHit(
                            act=summaries[act.id], match="number", section_number=None, snippet=None
                        )
                    )
                    seen.add((act.id, None))
        if len(query.strip()) >= 2:
            for act, section in await self._repo.search_text(query.strip(), LANGUAGE, SEARCH_LIMIT):
                key = (act.id, section.number if section else None)
                if key in seen or act.id not in summaries:
                    continue
                seen.add(key)
                hits.append(
                    ActHit(
                        act=summaries[act.id],
                        match="title" if section is None else "section",
                        section_number=section.number if section else None,
                        snippet=_snippet(section.text, query.strip()) if section else None,
                    )
                )
        return ActSearchResults(query=query, hits=hits[:SEARCH_LIMIT])

    async def bookmarks(self, user_id: uuid.UUID) -> list[ActBookmarkOut]:
        rows = await self._repo.bookmarks(user_id)
        served = {a.id: a for a in await self._repo.served_acts(LANGUAGE)}
        summaries = {s.id: s for s in await self._summaries(list(served.values()))}
        # a bookmark on an Act that is no longer served is not shown (it is kept, not deleted)
        return [
            ActBookmarkOut(act=summaries[r.content_id], created_at=r.created_at)
            for r in rows
            if r.content_id in summaries
        ]

    async def add_bookmark(self, user_id: uuid.UUID, act_id: uuid.UUID) -> ActBookmarkOut:
        """Idempotent: a repeated call returns the existing bookmark unchanged."""
        act = await self._repo.act(act_id)
        if act is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        row = await self._repo.bookmark(user_id, act_id)
        if row is None:
            try:
                row = await self._repo.add_bookmark(user_id, act_id)
            except IntegrityError:  # a concurrent identical request won the unique key
                row = await self._repo.bookmark(user_id, act_id)
                if row is None:
                    raise
        created_at = row.created_at
        summary = (await self._summaries([act]))[0]
        await self._repo.commit()
        return ActBookmarkOut(act=summary, created_at=created_at)

    async def remove_bookmark(self, user_id: uuid.UUID, act_id: uuid.UUID) -> None:
        """Idempotent: removing a bookmark that does not exist is not an error."""
        row = await self._repo.bookmark(user_id, act_id)
        if row is not None:
            await self._repo.delete_bookmark(row)
            await self._repo.commit()
