"""Loading the committed Learn module records as drafts (ADR 0013, P4, A7, A8; addendum R1, R5, R6).

Three parts, so that every decision is testable without a database:

- ``read_snapshot`` (async, reads only) gathers what is stored: the approved
  ``content_source`` row — locked ``FOR UPDATE`` in a write run, so two loads
  cannot interleave (R6) — the Part III Articles for it, every
  ``learning_module`` row for it, every ``content_relation`` row touching a
  module, and the existence and source of every endpoint those rows name;
- ``plan_learn_load`` (pure) decides, from the snapshot alone, what to insert
  and every conflict;
- ``apply_learn_load`` (async) inserts the plan inside the caller's
  transaction, and refuses a plan with any conflict before writing anything.

The rules:

- The source row must already be loaded (by ``scripts.load_part_iii``) with
  every approved value, and its checksum must be each record's
  ``source_checksum``. The module loader never creates it.
- Every linked Article must be loaded for that source and identical to its
  committed Part III record. Being ``verified`` is **not** required here: that is
  enforced when a module is approved, and by the validator (R1–R3).
- Exactly one module per slot 1–8. A slot holding two rows, a row in no slot or
  outside 1–8, is a conflict (R6).
- A module that is absent is inserted as ``draft`` — title, topic and order from
  its committed record; objective, body, reviewer and review time empty — with
  its relations ``(learning_module, explains, article)``. A module that is
  present and identical, its relations exactly the committed set, is left
  alone, whatever its status; its objective and body count as identical when
  empty or exactly a committed lesson's delivered text (the lesson tool writes
  them after the lesson's own review). Anything else is a conflict: a field that
  differs, a missing or extra relation, or any relation touching a module that
  is not of that shape (reversed, another relation type or endpoint type),
  points at nothing, or reaches another source (A7, R5).
- One conflict refuses everything. Rows are only ever inserted: never updated or
  deleted. Loading writes no review row and verifies nothing.

Reports name modules by order and Articles by number, never by content.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentRelation, ContentSource, LearningModule
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from scripts.part_iii.artifact import Artifact
from scripts.part_iii.learn_artifact import ExtractedModule, LearnArtifact
from scripts.part_iii.load import matches, source_conflicts, stored_articles
from scripts.part_iii.source import SOURCE_ROW

SLOTS = range(1, 9)
_MODULE = ContentType.LEARNING_MODULE.value
_ARTICLE = ContentType.ARTICLE.value
_EXPLAINS = RelationType.EXPLAINS.value


class LearnLoadError(Exception):
    """The load would conflict with what is stored; nothing is written."""


@dataclass(frozen=True, slots=True)
class StoredSource:
    id: uuid.UUID
    checksum: str | None
    conflicts: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StoredArticle:
    """A Part III Article row for the approved source, and whether it is its committed record."""

    id: uuid.UUID
    number: str
    identical: bool


@dataclass(frozen=True, slots=True)
class StoredModule:
    id: uuid.UUID
    order_index: int | None
    title: str | None
    topic: str | None
    objective: str | None
    body: str | None
    status: str


@dataclass(frozen=True, slots=True)
class StoredRelation:
    id: uuid.UUID
    from_type: str
    from_id: uuid.UUID
    to_type: str
    to_id: uuid.UUID
    relation_type: str


@dataclass(frozen=True, slots=True)
class LearnSnapshot:
    """What is stored, as far as the module load is concerned."""

    source: StoredSource | None
    articles: Mapping[str, StoredArticle] = field(default_factory=dict)
    modules: tuple[StoredModule, ...] = ()
    relations: tuple[StoredRelation, ...] = ()
    #: Every ``learning_module`` id a relation names → its source; absent means dangling.
    module_sources: Mapping[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    #: Every ``article`` id a relation names → its source; absent means dangling.
    article_sources: Mapping[uuid.UUID, uuid.UUID] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LearnLoadPlan:
    """What a load would do, worked out from the snapshot alone."""

    source_id: uuid.UUID | None
    inserts: tuple[int, ...]
    unchanged: tuple[int, ...]
    conflicts: tuple[str, ...]
    #: For each module to insert, the ids of its Articles, in committed order.
    links: Mapping[int, tuple[uuid.UUID, ...]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.conflicts

    @property
    def relation_inserts(self) -> int:
        return sum(len(self.links[order]) for order in self.inserts)

    def report(self) -> str:
        lines = [
            f"source: {'present' if self.source_id is not None else 'NOT LOADED'}",
            f"insert as draft: {len(self.inserts)} module(s) {list(self.inserts)}",
            f"insert relations: {self.relation_inserts}",
            f"unchanged: {len(self.unchanged)} module(s) {list(self.unchanged)}",
            f"conflicts (nothing written): {len(self.conflicts)}",
            *(f"  {conflict}" for conflict in self.conflicts),
        ]
        return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- the plan


def _source_conflicts(snapshot: LearnSnapshot, artifact: LearnArtifact) -> list[str]:
    source = snapshot.source
    if source is None:
        return ["the Part III source row is not loaded: run scripts.load_part_iii first"]
    found = [f"source: {conflict}" for conflict in source.conflicts]
    if any(module.source_checksum != source.checksum for module in artifact.modules):
        found.append("source: its checksum is not the module records' source_checksum")
    return found


def _article_conflicts(snapshot: LearnSnapshot, artifact: LearnArtifact) -> list[str]:
    found: list[str] = []
    for module in artifact.modules:
        for number in module.article_numbers:
            article = snapshot.articles.get(number)
            if article is None:
                found.append(f"module {module.order_index}: Article {number} is not loaded")
            elif not article.identical:
                found.append(
                    f"module {module.order_index}: Article {number} differs from its "
                    "committed record"
                )
    return found


def _slots(snapshot: LearnSnapshot) -> tuple[dict[int, StoredModule], list[str]]:
    by_slot: dict[int, list[StoredModule]] = {}
    found: list[str] = []
    for row in snapshot.modules:
        if row.order_index not in SLOTS:
            found.append(f"a module row ({row.id}) is in no slot 1-8")
            continue
        assert row.order_index is not None  # narrowed by SLOTS
        by_slot.setdefault(row.order_index, []).append(row)
    for slot, rows in sorted(by_slot.items()):
        if len(rows) > 1:
            found.append(f"slot {slot} holds {len(rows)} module rows")
    return {slot: rows[0] for slot, rows in by_slot.items() if len(rows) == 1}, found


def _relation_conflicts(
    snapshot: LearnSnapshot, source_id: uuid.UUID | None
) -> tuple[dict[uuid.UUID, list[uuid.UUID]], list[str]]:
    """Every relation touching a module must be ``(module, explains, article)`` within the
    approved source; returns each module's linked Article ids, and every conflict."""
    linked: dict[uuid.UUID, list[uuid.UUID]] = {}
    found: list[str] = []
    for relation in snapshot.relations:
        where = f"relation {relation.id}"
        shape = (relation.from_type, relation.relation_type, relation.to_type)
        if shape != (_MODULE, _EXPLAINS, _ARTICLE):
            found.append(f"{where}: {shape} is not (learning_module, explains, article)")
            continue
        module_source = snapshot.module_sources.get(relation.from_id)
        article_source = snapshot.article_sources.get(relation.to_id)
        if module_source is None:
            found.append(f"{where}: from a learning_module that does not exist")
        elif module_source != source_id:
            found.append(f"{where}: from a learning_module of another source")
        if article_source is None:
            found.append(f"{where}: to an article that does not exist")
        elif article_source != source_id:
            found.append(f"{where}: to an article of another source")
        if module_source == source_id and article_source == source_id:
            linked.setdefault(relation.from_id, []).append(relation.to_id)
    return linked, found


def committed_lesson_texts() -> dict[int, tuple[str, str]]:
    """Module order → the (objective, body) a delivered committed lesson leaves on it.

    Empty if the lesson file cannot be read: a module holding lesson text is then a
    conflict, so an unreadable file can only make the check stricter, never looser.
    """
    from scripts.learn_lesson.candidates import LessonCandidateError, read_lessons
    from scripts.part_iii.artifact import ArtifactError, read_artifact

    try:
        return read_lessons(read_artifact()).delivered_text()
    except (LessonCandidateError, ArtifactError):
        return {}


def _identical(
    row: StoredModule, module: ExtractedModule, delivered: Mapping[int, tuple[str, str]]
) -> bool:
    """Equal to the committed record; ``objective`` and ``body`` empty, or exactly the text
    of the committed lesson for that module (written only by the lesson delivery tool)."""
    text = (row.objective, row.body)
    return (
        row.order_index == module.order_index
        and row.title == module.title
        and row.topic == module.topic
        and (text == (None, None) or text == delivered.get(module.order_index))
    )


def plan_learn_load(
    snapshot: LearnSnapshot,
    artifact: LearnArtifact,
    delivered: Mapping[int, tuple[str, str]] | None = None,
) -> LearnLoadPlan:
    """Inserts and conflicts, decided from the snapshot alone (no database). ``delivered``
    defaults to the committed lessons' text (``committed_lesson_texts``)."""
    lessons = committed_lesson_texts() if delivered is None else delivered
    if snapshot.source is None:  # nothing else can be judged without it
        return LearnLoadPlan(None, (), (), tuple(_source_conflicts(snapshot, artifact)))
    source_id = snapshot.source.id
    conflicts = _source_conflicts(snapshot, artifact) + _article_conflicts(snapshot, artifact)
    by_slot, slot_conflicts = _slots(snapshot)
    linked, relation_conflicts = _relation_conflicts(snapshot, source_id)
    conflicts += slot_conflicts + relation_conflicts
    inserts: list[int] = []
    unchanged: list[int] = []
    links: dict[int, tuple[uuid.UUID, ...]] = {}
    for module in artifact.modules:
        expected = tuple(
            snapshot.articles[n].id for n in module.article_numbers if n in snapshot.articles
        )
        row = by_slot.get(module.order_index)
        if row is None:
            inserts.append(module.order_index)
            links[module.order_index] = expected
            continue
        stored = linked.get(row.id, [])
        if not _identical(row, module, lessons):
            conflicts.append(
                f"module {module.order_index}: differs from its committed record ({row.status})"
            )
        if len(stored) != len(set(stored)) or set(stored) != set(expected):
            conflicts.append(
                f"module {module.order_index}: its relations are not the committed Articles"
            )
        if _identical(row, module, lessons) and sorted(stored) == sorted(expected):
            unchanged.append(module.order_index)
    return LearnLoadPlan(
        source_id=source_id,
        inserts=tuple(inserts),
        unchanged=tuple(unchanged),
        conflicts=tuple(conflicts),
        links=links,
    )


# ------------------------------------------------------------------ the database parts


def _source_query(*, lock: bool) -> Select[tuple[ContentSource]]:
    """The approved source row; ``FOR UPDATE`` in a write run (a read-only one cannot lock)."""
    statement = select(ContentSource).where(
        ContentSource.document == SOURCE_ROW["document"],
        ContentSource.version == SOURCE_ROW["version"],
    )
    return statement.with_for_update() if lock else statement


async def read_snapshot(session: AsyncSession, part_iii: Artifact, *, lock: bool) -> LearnSnapshot:
    """Read everything the plan needs; with ``lock``, the source row first, ``FOR UPDATE``."""
    source = (await session.execute(_source_query(lock=lock))).scalar_one_or_none()
    if source is None:
        return LearnSnapshot(source=None)
    extracted = part_iii.by_number()
    articles = {
        number: StoredArticle(
            row.id, number, number in extracted and matches(row, extracted[number])
        )
        for number, row in (await stored_articles(session, source.id)).items()
    }
    module_rows = (
        await session.execute(select(LearningModule).where(LearningModule.source_id == source.id))
    ).scalars()
    relation_rows = (
        await session.execute(
            select(ContentRelation).where(
                or_(
                    ContentRelation.from_type == ContentType.LEARNING_MODULE,
                    ContentRelation.to_type == ContentType.LEARNING_MODULE,
                )
            )
        )
    ).scalars()
    relations = tuple(
        StoredRelation(
            r.id, r.from_type.value, r.from_id, r.to_type.value, r.to_id, r.relation_type.value
        )
        for r in relation_rows
    )
    return LearnSnapshot(
        source=StoredSource(source.id, source.checksum, tuple(source_conflicts(source))),
        articles=articles,
        modules=tuple(
            StoredModule(
                row.id,
                row.order_index,
                row.title,
                row.topic,
                row.objective,
                row.body,
                row.verification_status.value,
            )
            for row in module_rows
        ),
        relations=relations,
        module_sources=await _sources(session, LearningModule, _endpoints(relations, _MODULE)),
        article_sources=await _sources(session, Article, _endpoints(relations, _ARTICLE)),
    )


def _endpoints(relations: Sequence[StoredRelation], kind: str) -> set[uuid.UUID]:
    ids = {r.from_id for r in relations if r.from_type == kind}
    return ids | {r.to_id for r in relations if r.to_type == kind}


async def _sources(
    session: AsyncSession, model: type[LearningModule] | type[Article], ids: set[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    if not ids:
        return {}
    rows = await session.execute(select(model.id, model.source_id).where(model.id.in_(ids)))
    return {row_id: source_id for row_id, source_id in rows.tuples()}


def _draft(module: ExtractedModule, source_id: uuid.UUID) -> LearningModule:
    return LearningModule(
        title=module.title,
        objective=None,
        body=None,
        topic=module.topic,
        order_index=module.order_index,
        source_id=source_id,
        verification_status=VerificationStatus.DRAFT,
        reviewer_id=None,
        reviewed_at=None,
    )


async def apply_learn_load(
    session: AsyncSession, artifact: LearnArtifact, plan: LearnLoadPlan
) -> tuple[int, int]:
    """Insert the plan in the caller's transaction: (modules, relations) inserted."""
    if not plan.ok or plan.source_id is None:
        raise LearnLoadError(plan.report())
    by_order = artifact.by_order()
    relations = 0
    for order in plan.inserts:
        row = _draft(by_order[order], plan.source_id)
        session.add(row)
        await session.flush()
        session.add_all(
            ContentRelation(
                from_type=ContentType.LEARNING_MODULE,
                from_id=row.id,
                to_type=ContentType.ARTICLE,
                to_id=article_id,
                relation_type=RelationType.EXPLAINS,
            )
            for article_id in plan.links[order]
        )
        relations += len(plan.links[order])
    await session.flush()
    return len(plan.inserts), relations
