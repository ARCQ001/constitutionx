"""Loading the Learn modules on a migrated database — ADR 0013 (P4, A7, A8; addendum R1, R5,
R6).

Each test runs in a transaction that is rolled back. Part III is loaded first, unchanged,
by its own loader; the module loader then reads the database, plans and inserts. Rows are
altered directly to stand for what the loader must refuse. Nothing here is a review.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentRelation, ContentReview, LearningModule
from app.db.models.enums import ContentType, RelationType, VerificationStatus
from scripts.part_iii.artifact import read_artifact
from scripts.part_iii.learn_artifact import read_learn_artifact
from scripts.part_iii.learn_load import (
    LearnLoadError,
    LearnLoadPlan,
    apply_learn_load,
    plan_learn_load,
    read_snapshot,
)
from scripts.part_iii.load import apply_load, find_source, plan_load

PART_III = read_artifact()
LEARN = read_learn_artifact()
NOT_LINKED = ("31", "31D", "32A")


async def load_part_iii(session: AsyncSession) -> None:
    await apply_load(session, PART_III, await plan_load(session, PART_III))


async def plan(session: AsyncSession, *, lock: bool = True) -> LearnLoadPlan:
    session.expire_all()  # read what the database holds, not what the session remembers
    return plan_learn_load(await read_snapshot(session, PART_III, lock=lock), LEARN)


async def load_modules(session: AsyncSession) -> tuple[int, int]:
    return await apply_learn_load(session, LEARN, await plan(session))


async def counts(session: AsyncSession) -> tuple[int, int, int]:
    """(modules, relations touching a module, module review rows)."""
    modules = await session.scalar(select(func.count()).select_from(LearningModule))
    relations = await session.scalar(
        select(func.count())
        .select_from(ContentRelation)
        .where(
            (ContentRelation.from_type == ContentType.LEARNING_MODULE)
            | (ContentRelation.to_type == ContentType.LEARNING_MODULE)
        )
    )
    reviews = await session.scalar(
        select(func.count())
        .select_from(ContentReview)
        .where(ContentReview.content_type == ContentType.LEARNING_MODULE)
    )
    return int(modules or 0), int(relations or 0), int(reviews or 0)


async def article_ids(session: AsyncSession) -> dict[str, uuid.UUID]:
    rows = await session.execute(select(Article.number, Article.id).where(Article.part == "III"))
    return {number: row_id for number, row_id in rows.tuples()}


async def module_ids(session: AsyncSession) -> dict[int, uuid.UUID]:
    rows = await session.execute(select(LearningModule.order_index, LearningModule.id))
    return {order: row_id for order, row_id in rows.tuples() if order is not None}


# ------------------------------------------------------------------- a clean load


async def test_the_eight_modules_and_27_relations_load_as_drafts(session: AsyncSession) -> None:
    await load_part_iii(session)

    assert await load_modules(session) == (8, 27)
    assert await counts(session) == (8, 27, 0)
    rows = (
        await session.execute(select(LearningModule).order_by(LearningModule.order_index))
    ).scalars()
    modules = list(rows)
    assert [(m.order_index, m.title, m.topic) for m in modules] == [
        (m.order_index, m.title, m.topic) for m in LEARN.modules
    ]
    assert all(m.verification_status is VerificationStatus.DRAFT for m in modules)
    assert all(m.reviewer_id is None and m.reviewed_at is None for m in modules)
    assert all(m.objective is None and m.body is None for m in modules)


async def test_relations_are_exactly_the_committed_links(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    numbers = {row_id: number for number, row_id in (await article_ids(session)).items()}
    orders = {row_id: order for order, row_id in (await module_ids(session)).items()}

    relations = list((await session.execute(select(ContentRelation))).scalars())

    assert {(r.from_type, r.relation_type, r.to_type) for r in relations} == {
        (ContentType.LEARNING_MODULE, RelationType.EXPLAINS, ContentType.ARTICLE)
    }
    linked: dict[int, set[str]] = {}
    for relation in relations:
        linked.setdefault(orders[relation.from_id], set()).add(numbers[relation.to_id])
    assert linked == {m.order_index: set(m.article_numbers) for m in LEARN.modules}
    assert not {n for links in linked.values() for n in links} & set(NOT_LINKED)


async def test_draft_articles_are_enough_to_load(session: AsyncSession) -> None:
    """R1: the Part III Articles are drafts, never verified, and the load still succeeds."""
    await load_part_iii(session)
    statuses = await session.scalars(select(Article.verification_status).distinct())

    assert set(statuses) == {VerificationStatus.DRAFT}
    assert (await plan(session)).ok


async def test_loading_again_plans_nothing(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)

    again = await plan(session)

    assert again.ok and again.inserts == () and again.unchanged == tuple(range(1, 9))
    assert await counts(session) == (8, 27, 0)


async def test_a_partial_load_gets_only_the_missing_modules(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    eighth = (await module_ids(session))[8]
    await session.execute(delete(ContentRelation).where(ContentRelation.from_id == eighth))
    await session.execute(delete(LearningModule).where(LearningModule.id == eighth))

    assert await load_modules(session) == (1, 4)
    assert await counts(session) == (8, 27, 0)


async def test_the_source_row_is_read_for_update_in_a_write_run(session: AsyncSession) -> None:
    """R6: the lock is taken on a real transaction without error; a read-only plan takes none."""
    await load_part_iii(session)

    assert (await plan(session, lock=True)).ok
    assert (await plan(session, lock=False)).ok


# ------------------------------------------------------------------- conflicts write nothing


async def _refused(session: AsyncSession, message: str) -> None:
    before = await counts(session)
    refused = await plan(session)

    assert any(message in conflict for conflict in refused.conflicts), refused.conflicts
    with pytest.raises(LearnLoadError):
        await apply_learn_load(session, LEARN, refused)
    assert await counts(session) == before


async def test_a_missing_source_refuses_the_load(session: AsyncSession) -> None:
    assert await find_source(session) is None

    refused = await plan(session)

    assert refused.conflicts == (
        "the Part III source row is not loaded: run scripts.load_part_iii first",
    )


async def test_a_changed_article_refuses_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await session.execute(update(Article).where(Article.number == "21A").values(title="Changed"))

    await _refused(session, "module 3: Article 21A differs from its committed record")


async def test_a_changed_module_refuses_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    await session.execute(
        update(LearningModule).where(LearningModule.order_index == 1).values(title="Generals")
    )

    await _refused(session, "module 1: differs from its committed record (draft)")


async def test_an_extra_relation_refuses_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    session.add(
        ContentRelation(
            from_type=ContentType.LEARNING_MODULE,
            from_id=(await module_ids(session))[7],
            to_type=ContentType.ARTICLE,
            to_id=(await article_ids(session))["31D"],
            relation_type=RelationType.EXPLAINS,
        )
    )
    await session.flush()

    await _refused(session, "module 7: its relations are not the committed Articles")


async def test_a_reversed_relation_refuses_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    session.add(
        ContentRelation(
            from_type=ContentType.ARTICLE,
            from_id=(await article_ids(session))["12"],
            to_type=ContentType.LEARNING_MODULE,
            to_id=(await module_ids(session))[1],
            relation_type=RelationType.EXPLAINS,
        )
    )
    await session.flush()

    await _refused(session, "is not (learning_module, explains, article)")


async def test_a_missing_relation_refuses_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    await session.execute(
        delete(ContentRelation).where(
            ContentRelation.from_id == (await module_ids(session))[2],
            ContentRelation.to_id == (await article_ids(session))["14"],
        )
    )

    await _refused(session, "module 2: its relations are not the committed Articles")


async def test_two_modules_in_one_slot_refuse_the_load(session: AsyncSession) -> None:
    await load_part_iii(session)
    await load_modules(session)
    source = await find_source(session)
    assert source is not None
    twin = LEARN.by_order()[4]
    session.add(
        LearningModule(
            title=twin.title,
            topic=twin.topic,
            order_index=4,
            source_id=source.id,
            verification_status=VerificationStatus.DRAFT,
        )
    )
    await session.flush()

    await _refused(session, "slot 4 holds 2 module rows")
