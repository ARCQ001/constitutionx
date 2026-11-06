"""Whole-Constitution Learn reads, search and bookmarks — ADR 0019 (proposed); REQ-CNT-003.

Deterministic and AI-free: reading, navigating and searching never call a model. Only served
content is returned; a unit, Article or explanation that exists but is not served is "not
found", exactly like one that does not exist, so a draft's existence is never disclosed.

Ordering is the printed order (``order_index`` from the reconciled inventory). Where an
Article has no source detail yet (the 0013 rows are not loaded), it falls back to the §9.8
order: numeric prefix, then the number as text — 21 < 21A < 22, 239A < 239AA < 239B.

Search is by Article number (``21`` finds Article 21 first and lists 21A, 21B … only after it,
marked as other Articles numbered 21-something), by title and by text. The query is data:
LIKE metacharacters are escaped and it is never echoed in an error.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, ErrorCode
from app.db.models.constitution import (
    ArticleExplanation,
    ConstitutionNode,
    ConstitutionNodeExplanation,
)
from app.db.models.content import ContentSource
from app.db.models.enums import ContentType
from app.repositories.constitution_repo import (
    ArticleRow,
    ConstitutionRepository,
    IndexRow,
    like_pattern,
)
from app.schemas.constitution import (
    ArticleReading,
    BookmarkOut,
    Crumb,
    Edition,
    ExplanationOut,
    OfflinePack,
    Outline,
    OutlineItem,
    Related,
    SearchHit,
    SearchResults,
    UnitDetail,
    UnitExplanationOut,
)
from app.schemas.jsonb.constitution import Structure, structure_sha256
from app.schemas.provenance import SourceProvenance

LANGUAGE = "en"
SEARCH_LIMIT = 50
_UNLOADED = 10**6  # Articles without a source detail sort after every printed position
_IDENTIFIER = re.compile(r"^(?:art(?:icle)?\.?\s*)?(\d{1,3})\s*-?\s*([a-z]{0,3})$", re.I)
_MENTION = re.compile(r"\barticles?\s+((?:\d{1,3}[A-Z]{0,3}(?:\s*(?:,|and|or|to)\s*)?)+)")
_MENTIONED_NUMBER = re.compile(r"\d{1,3}[A-Z]{0,3}")
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth"
_SCHEDULE = re.compile(r"\b(" + "|".join(_ORDINALS.split()) + r")\s+schedule\b", re.I)
_PREFIX = re.compile(r"^(\d+)")


def number_key(number: str) -> tuple[int, str]:
    """The §9.8 order: numeric prefix, then the number as text."""
    match = _PREFIX.match(number)
    return (int(match.group(1)) if match else 0, number)


def normalise_number(query: str) -> str | None:
    """``"article 21a"`` → ``"21A"``; ``None`` when the query is not an Article number."""
    match = _IDENTIFIER.match(query.strip())
    return None if match is None else match.group(1) + match.group(2).upper()


def mentioned_numbers(text: str) -> list[str]:
    """The Article numbers the body of a text mentions ("articles 14, 19 and 21")."""
    body = text.partition("\n---\n")[0]
    return [n for m in _MENTION.finditer(body) for n in _MENTIONED_NUMBER.findall(m.group(1))]


def mentioned_schedules(text: str) -> list[str]:
    """The Schedules the body of a text mentions, as inventory keys (``schedule:tenth``)."""
    body = text.partition("\n---\n")[0]
    return [f"schedule:{m.group(1).lower()}" for m in _SCHEDULE.finditer(body)]


def _crumb_row(row: IndexRow) -> Crumb:
    return Crumb(kind="article", id=row.id, key=f"article:{row.number}", ident=row.number,
                 number=row.number, title=row.title)  # fmt: skip


def _crumb_node(node: ConstitutionNode) -> Crumb:
    return Crumb(kind=node.kind, id=node.id, key=node.key, ident=node.ident,  # type: ignore[arg-type]
                 number=None, title=node.title)  # fmt: skip


def _edition(source: ContentSource) -> Edition:
    return Edition(source_id=source.id, authority=source.authority, document=source.document,
                   version=source.version, effective_date=source.effective_date,
                   checksum=source.checksum)  # fmt: skip


def _provenance(source: ContentSource) -> SourceProvenance:
    return SourceProvenance(id=source.id, authority=source.authority, document=source.document,
                            source_type=source.source_type, version=source.version,
                            effective_date=source.effective_date)  # fmt: skip


def _explanation_out(found: ArticleExplanation) -> ExplanationOut:
    return ExplanationOut(
        article_id=found.article_id,
        language=found.language,
        version=found.version,
        body=found.body,
        verification_status=found.verification_status,
        reviewed_at=found.reviewed_at,
    )


def _unit_explanation_out(found: ConstitutionNodeExplanation) -> UnitExplanationOut:
    return UnitExplanationOut(
        unit_id=found.node_id,
        language=found.language,
        version=found.version,
        body=found.body,
        verification_status=found.verification_status,
        reviewed_at=found.reviewed_at,
    )


def _snippet(text: str | None, query: str, width: int = 90) -> str | None:
    if not text:
        return None
    at = text.lower().find(query.lower())
    if at < 0:
        return None
    start, end = max(0, at - width), min(len(text), at + len(query) + width)
    body = text[start:end].replace("\n", " ")
    return ("…" if start else "") + body + ("…" if end < len(text) else "")


@dataclass(frozen=True, slots=True)
class _Index:
    """Served Articles in printed order, and served units by id."""

    articles: list[IndexRow]
    nodes: dict[uuid.UUID, ConstitutionNode]
    explained_units: frozenset[uuid.UUID] = frozenset()
    layouts: frozenset[tuple[uuid.UUID, str]] = frozenset()

    def served_layout(
        self, row_id: uuid.UUID, layout: str, structure: Structure | None
    ) -> tuple[str, Structure | None]:
        """A structured layout is served only with an approval of that exact structure;
        otherwise the reader gets the text as extracted, line by line (ADR 0019, decision 11)."""
        if structure is None:
            return layout, None
        if (row_id, structure_sha256(structure.model_dump(mode="json"))) in self.layouts:
            return layout, structure
        return "lines", None

    def by_number(self) -> dict[str, IndexRow]:
        return {row.number: row for row in self.articles}

    def by_key(self) -> dict[str, ConstitutionNode]:
        return {node.key: node for node in self.nodes.values()}

    def chain(self, node_id: uuid.UUID | None) -> list[ConstitutionNode]:
        """The unit and its served ancestors, outermost first."""
        chain: list[ConstitutionNode] = []
        while node_id is not None and node_id in self.nodes:
            node = self.nodes[node_id]
            chain.append(node)
            node_id = node.parent_id
        return list(reversed(chain))


@dataclass
class _Hits:
    """Search hits in rank order, each target once, at most ``SEARCH_LIMIT``."""

    hits: list[SearchHit] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)

    def add(self, crumb: Crumb, match: str, snippet: str | None = None) -> None:
        if crumb.key not in self.seen and len(self.hits) < SEARCH_LIMIT:
            self.seen.add(crumb.key)
            self.hits.append(SearchHit(target=crumb, match=match, snippet=snippet))  # type: ignore[arg-type]


class ConstitutionService:
    def __init__(self, repo: ConstitutionRepository) -> None:
        self._repo = repo

    async def _index(self) -> _Index:
        articles = await self._repo.article_index()
        articles.sort(
            key=lambda r: (
                r.order_index if r.order_index is not None else _UNLOADED,
                *number_key(r.number),
            )
        )
        nodes = {node.id: node for node in await self._repo.served_nodes()}
        explained = frozenset(await self._repo.explained_unit_ids(LANGUAGE))
        return _Index(articles, nodes, explained, await self._repo.approved_layouts())

    # --- outline ----------------------------------------------------------------------------

    def _node_item(self, node: ConstitutionNode, index: _Index) -> OutlineItem:
        return OutlineItem(
            kind=node.kind, id=node.id, key=node.key, ident=node.ident, number=None,  # type: ignore[arg-type]
            title=node.title, legal_status=node.legal_status,
            depth=len(index.chain(node.parent_id)), has_text=bool(node.official_text),
            has_explanation=node.id in index.explained_units,
        )  # fmt: skip

    async def outline(self) -> Outline:
        index = await self._index()
        explained = await self._repo.explained_article_ids(LANGUAGE)
        items = [(float(n.order_index), self._node_item(n, index)) for n in index.nodes.values()]
        headed = {n.key for n in index.nodes.values() if n.kind == "part"}
        for position, row in enumerate(index.articles):
            loaded = row.order_index is not None
            order = float(row.order_index if row.order_index is not None else _UNLOADED + position)
            depth = len(index.chain(row.node_id)) if loaded else 0
            part_key = f"part:{row.part}" if row.part else None
            if part_key is not None and part_key not in headed:
                # its Part's unit is not served (not loaded, or not reviewed yet): a heading
                # built from ``article.part``, so served Articles never lose their Part
                headed.add(part_key)
                items.append((order - 0.5, OutlineItem(
                    kind="part", id=None, key=part_key, ident=f"Part {row.part}",
                    number=None, title=None, legal_status=None, depth=0, has_text=False,
                    has_explanation=False,
                )))  # fmt: skip
            if part_key is not None:
                depth = max(depth, 1)
            items.append((order, OutlineItem(
                kind="article", id=row.id, key=f"article:{row.number}", ident=row.number,
                number=row.number, title=row.title, legal_status=row.legal_status, depth=depth,
                has_text=row.has_text, has_explanation=row.id in explained,
            )))  # fmt: skip
        items.sort(key=lambda pair: pair[0])
        source = await self._repo.source(index.articles[0].source_id) if index.articles else None
        return Outline(
            edition=None if source is None else _edition(source),
            items=[item for _, item in items],
        )

    # --- units ------------------------------------------------------------------------------

    async def unit(self, node_id: uuid.UUID) -> UnitDetail:
        node = await self._repo.node(node_id)
        source = None if node is None else await self._repo.source(node.source_id)
        if node is None or source is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return self._unit(node, await self._index(), source)

    def _unit(self, node: ConstitutionNode, index: _Index, source: ContentSource) -> UnitDetail:
        ordered = sorted(index.nodes.values(), key=lambda n: n.order_index)
        at = next(i for i, n in enumerate(ordered) if n.id == node.id)
        children = [_crumb_node(n) for n in ordered if n.parent_id == node.id]
        children += [_crumb_row(r) for r in index.articles if r.node_id == node.id]
        layout, structure = index.served_layout(node.id, node.layout, node.structure)
        return UnitDetail(
            id=node.id, key=node.key, kind=node.kind, ident=node.ident, title=node.title,  # type: ignore[arg-type]
            contents_title=node.contents_title, legal_status=node.legal_status,
            official_text=node.official_text, layout=layout,
            indents=None if node.indents is None else list(node.indents.levels),
            structure=structure, source_pages=node.source_pages, notes=node.notes,
            location=[_crumb_node(n) for n in index.chain(node.parent_id)],
            children=children, has_explanation=node.id in index.explained_units,
            previous=_crumb_node(ordered[at - 1]) if at > 0 else None,
            next=_crumb_node(ordered[at + 1]) if at + 1 < len(ordered) else None,
            edition=_edition(source),
        )  # fmt: skip

    # --- Articles ---------------------------------------------------------------------------

    def _related(self, number: str, text: str | None, index: _Index) -> list[Related]:
        found: list[Crumb] = []
        seen = {f"article:{number}"}
        numbers, nodes = index.by_number(), index.by_key()
        for mentioned in mentioned_numbers(text or ""):
            row = numbers.get(mentioned)
            if row is not None and f"article:{mentioned}" not in seen:
                seen.add(f"article:{mentioned}")
                found.append(_crumb_row(row))
        for key in mentioned_schedules(text or ""):
            if key in nodes and key not in seen:
                seen.add(key)
                found.append(_crumb_node(nodes[key]))
        return [Related(target=crumb, reason="mentioned_in_text") for crumb in found[:20]]

    async def article(self, article_id: uuid.UUID) -> ArticleReading:
        row = await self._repo.article(article_id)
        source = None if row is None else await self._repo.source(row.article.source_id)
        if row is None or source is None:
            raise AppError(ErrorCode.ARTICLE_NOT_FOUND)
        explained = await self._repo.explanation(row.article.id, LANGUAGE) is not None
        return self._reading(row, await self._index(), source, explained=explained)

    def _reading(
        self, row: ArticleRow, index: _Index, source: ContentSource, *, explained: bool
    ) -> ArticleReading:
        article, detail = row.article, row.detail
        at = next(i for i, r in enumerate(index.articles) if r.id == article.id)
        previous = index.articles[at - 1] if at > 0 else None
        following = index.articles[at + 1] if at + 1 < len(index.articles) else None
        layout, structure = index.served_layout(
            article.id,
            detail.layout if detail else "paragraphs",
            detail.structure if detail else None,
        )
        return ArticleReading(
            id=article.id, number=article.number, title=article.title,
            contents_title=detail.contents_title if detail else None,
            body_title=detail.body_title if detail else None,
            part=article.part, chapter=article.chapter,
            legal_status=detail.legal_status if detail else None,
            official_text=article.official_text,
            layout=layout,
            indents=list(detail.indents.levels) if detail and detail.indents else None,
            structure=structure,
            source_pages=detail.source_pages if detail else None,
            notes=detail.notes if detail else None,
            location=[_crumb_node(n) for n in index.chain(detail.node_id if detail else None)],
            previous=_crumb_row(previous) if previous else None,
            next=_crumb_row(following) if following else None,
            related=self._related(article.number, article.official_text, index),
            has_explanation=explained,
            verification_status=article.verification_status,
            reviewed_at=article.reviewed_at,
            source=_provenance(source),
        )  # fmt: skip

    async def offline_pack(self) -> OfflinePack:
        """Everything served, in one read: the outline, every Article as the reader shows it,
        every unit and every served explanation, for the app's offline copy (section 31)."""
        outline = await self.outline()
        if outline.edition is None:
            return OfflinePack(
                outline=outline, articles=[], units=[], explanations=[], unit_explanations=[]
            )
        index = await self._index()
        source = await self._repo.source(outline.edition.source_id)
        assert source is not None
        explained = await self._repo.explained_article_ids(LANGUAGE)
        rows = await self._repo.served_article_rows()
        articles = [
            self._reading(r, index, source, explained=r.article.id in explained) for r in rows
        ]
        units = [self._unit(n, index, source) for n in index.nodes.values()]
        explanations = [_explanation_out(e) for e in await self._repo.served_explanations(LANGUAGE)]
        unit_explanations = [
            _unit_explanation_out(e) for e in await self._repo.served_unit_explanations(LANGUAGE)
        ]
        return OfflinePack(
            outline=outline, articles=articles, units=units, explanations=explanations,
            unit_explanations=unit_explanations,
        )  # fmt: skip

    async def explanation(self, article_id: uuid.UUID) -> ExplanationOut:
        if await self._repo.article(article_id) is None:
            raise AppError(ErrorCode.ARTICLE_NOT_FOUND)
        found = await self._repo.explanation(article_id, LANGUAGE)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return _explanation_out(found)

    async def unit_explanation(self, node_id: uuid.UUID) -> UnitExplanationOut:
        if await self._repo.node(node_id) is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        found = await self._repo.unit_explanation(node_id, LANGUAGE)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        return _unit_explanation_out(found)

    # --- search -----------------------------------------------------------------------------

    async def search(self, query: str) -> SearchResults:
        query = " ".join(query.split())
        index = await self._index()
        hits = _Hits()
        number = normalise_number(query)
        if number is not None:
            rows = index.by_number()
            if number in rows:
                hits.add(_crumb_row(rows[number]), "number")
            digits = number_key(number)[0]
            for row in index.articles:
                if number_key(row.number)[0] == digits:
                    hits.add(_crumb_row(row), "number_variant")
        if len(query) >= 2:
            await self._text_hits(query, index, hits)
        return SearchResults(query=query, hits=hits.hits)

    async def _text_hits(self, query: str, index: _Index, hits: _Hits) -> None:
        """Title matches first (each query capped on its own, so a late title is never cut off
        by earlier text matches), then text matches; ``_Hits`` keeps each target once."""
        pattern, rows = like_pattern(query), index.by_number()
        for titles_only in (True, False):
            match = "title" if titles_only else "text"
            for found in await self._repo.search_articles(pattern, SEARCH_LIMIT, titles_only):
                light = rows.get(found.article.number)
                if light is not None:
                    snippet = None if titles_only else _snippet(found.article.official_text, query)
                    hits.add(_crumb_row(light), match, snippet)
            for node in await self._repo.search_nodes(pattern, SEARCH_LIMIT, titles_only):
                snippet = None if titles_only else _snippet(node.official_text, query)
                hits.add(_crumb_node(node), match, snippet)

    # --- bookmarks --------------------------------------------------------------------------

    async def _target(self, content_type: ContentType, content_id: uuid.UUID) -> Crumb:
        if content_type is ContentType.ARTICLE:
            row = await self._repo.article(content_id)
            if row is not None:
                article = row.article
                return Crumb(kind="article", id=article.id, key=f"article:{article.number}",
                             ident=article.number, number=article.number,
                             title=article.title)  # fmt: skip
        elif content_type is ContentType.CONSTITUTION_NODE:
            node = await self._repo.node(content_id)
            if node is not None:
                return _crumb_node(node)
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND)

    async def bookmarks(self, user_id: uuid.UUID) -> list[BookmarkOut]:
        """The user's Learn bookmarks whose target is still served, newest first."""
        result: list[BookmarkOut] = []
        for row in await self._repo.bookmarks(user_id):
            try:
                target = await self._target(row.content_type, row.content_id)
            except AppError:
                continue  # no longer served: the row is kept, not shown
            result.append(BookmarkOut(content_type=row.content_type.value, target=target,  # type: ignore[arg-type]
                                      created_at=row.created_at))  # fmt: skip
        return result

    async def add_bookmark(
        self, user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> BookmarkOut:
        """Idempotent: a repeated call returns the existing bookmark unchanged."""
        target = await self._target(content_type, content_id)
        row = await self._repo.bookmark(user_id, content_type, content_id)
        if row is None:
            try:
                row = await self._repo.add_bookmark(user_id, content_type, content_id)
            except IntegrityError:  # a concurrent identical request won the unique key
                row = await self._repo.bookmark(user_id, content_type, content_id)
                if row is None:
                    raise
        created_at = row.created_at  # read before the commit expires the row
        await self._repo.commit()
        return BookmarkOut(content_type=content_type.value, target=target,  # type: ignore[arg-type]
                           created_at=created_at)  # fmt: skip

    async def remove_bookmark(
        self, user_id: uuid.UUID, content_type: ContentType, content_id: uuid.UUID
    ) -> None:
        """Idempotent: removing a bookmark that is not there succeeds."""
        row = await self._repo.bookmark(user_id, content_type, content_id)
        if row is not None:
            await self._repo.delete_bookmark(row)
            await self._repo.commit()
