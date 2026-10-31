"""The whole-Constitution Learn reads, search and bookmarks over the full corpus — ADR 0019.

Each test runs in a rolled-back transaction on the guarded test database. The corpus is the
committed extraction, loaded by the real loader; to serve it, the loader's **test-only** fixture
review marks this run's drafts verified (``*_test`` databases only). That is a test fixture, not
a content review. The reconciliation checks run over every inventory entry, not a sample.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models.content import Article
from app.db.models.enums import ContentType, VerificationStatus
from app.db.models.identity import User
from app.repositories.constitution_repo import ConstitutionRepository
from app.services.constitution_service import ConstitutionService, normalise_number, number_key
from scripts.constitution.load import apply_load, fixture_review, plan_load, read_corpus
from scripts.part_iii import load as part_iii_load
from scripts.part_iii.artifact import read_artifact
from tests.database.factories import PLACEHOLDER_HASH

CORPUS = read_corpus()


async def _served_corpus(session: AsyncSession) -> ConstitutionService:
    artifact = read_artifact()
    await part_iii_load.apply_load(
        session, artifact, await part_iii_load.plan_load(session, artifact)
    )
    for row in (await session.execute(select(Article))).scalars():
        row.verification_status = VerificationStatus.VERIFIED  # as the demo holds Part III
    inserted = await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    await fixture_review(session, inserted)
    return ConstitutionService(ConstitutionRepository(session))


async def test_every_inventory_entry_is_reachable_in_printed_order(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    keys = [item.key for item in outline.items]
    assert keys == [e["key"] for e in CORPUS.inventory["entries"]]
    assert outline.edition is not None and outline.edition.version == "2026-05-01"
    depths = {item.key: item.depth for item in outline.items}
    assert depths["part:V"] == 0 and depths["chapter:V/I"] == 1
    assert depths["article:52"] == 3  # Part V › Chapter I › "The President and Vice-President"


async def test_every_article_opens_with_its_full_text_and_neighbours(
    session: AsyncSession,
) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    articles = [i for i in outline.items if i.kind == "article"]
    texts = {r["number"]: r["official_text"] or None for r in CORPUS.articles}
    previous_id: uuid.UUID | None = None
    for position, item in enumerate(articles):
        assert item.id is not None
        reading = await service.article(item.id)
        assert reading.official_text == texts[item.number], item.number
        assert (reading.previous.id if reading.previous else None) == previous_id
        if position + 1 < len(articles):
            assert reading.next is not None and reading.next.id == articles[position + 1].id
        previous_id = item.id


async def test_21_and_21a_are_distinct_and_ordered(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    numbers = [i.number for i in outline.items if i.kind == "article"]
    assert numbers.index("21") + 1 == numbers.index("21A")
    assert numbers.index("239A") < numbers.index("239AA") < numbers.index("239B")
    hits = (await service.search("21")).hits
    assert hits[0].target.number == "21" and hits[0].match == "number"
    assert hits[1].target.number == "21A" and hits[1].match == "number_variant"
    assert (await service.search("Article 21A")).hits[0].target.number == "21A"
    assert (await service.search("243-zi")).hits[0].target.number == "243ZI"


async def test_title_and_text_search(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    by_title = (await service.search("Abolition of Untouchability")).hits
    assert by_title[0].target.number == "17" and by_title[0].match == "title"
    by_text = (await service.search("Bodoland Territorial Council")).hits
    assert any(h.target.key == "schedule:sixth" and h.snippet for h in by_text)
    assert (await service.search("100%_")).hits == []  # metacharacters are data
    # Article 107 mentions Money Bills earlier in print; the titles of 109 and 110 rank above it
    money = [(h.target.number, h.match) for h in (await service.search("Money Bill")).hits]
    assert money[:2] == [("109", "title"), ("110", "title")]
    assert money.index(("107", "text")) > 1


async def test_units_have_text_children_and_place(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    ids = {i.key: i.id for i in outline.items}
    preamble = await service.unit(ids["preamble"])  # type: ignore[arg-type]
    assert preamble.official_text and "WE, THE PEOPLE OF INDIA" in preamble.official_text
    seventh = await service.unit(ids["schedule:seventh"])  # type: ignore[arg-type]
    assert [c.key for c in seventh.children] == [
        "schedule_part:seventh/List_I",
        "schedule_part:seventh/List_II",
        "schedule_part:seventh/List_III",
    ]
    chapter = await service.unit(ids["chapter:V/I"])  # type: ignore[arg-type]
    assert [c.key for c in chapter.location] == ["part:V"]


async def test_omitted_entries_are_discoverable_with_their_evidence(
    session: AsyncSession,
) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    item = next(i for i in outline.items if i.key == "article:238")
    assert item.legal_status == "omitted" and not item.has_text
    reading = await service.article(item.id)  # type: ignore[arg-type]
    assert reading.official_text is None
    assert reading.notes is not None and reading.notes.omission_evidence is not None


async def test_related_provisions_come_from_the_text(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    ids = {i.key: i.id for i in outline.items}
    reading = await service.article(ids["article:35"])  # type: ignore[arg-type]
    mentioned = {r.target.key for r in reading.related}
    assert {"article:16", "article:32", "article:33", "article:34"} <= mentioned
    tenth = await service.article(ids["article:102"])  # type: ignore[arg-type]
    assert "schedule:tenth" in {r.target.key for r in tenth.related}


async def test_drafts_are_not_served(session: AsyncSession) -> None:
    artifact = read_artifact()
    await part_iii_load.apply_load(
        session, artifact, await part_iii_load.plan_load(session, artifact)
    )
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))  # drafts only
    service = ConstitutionService(ConstitutionRepository(session))
    outline = await service.outline()
    assert outline.items == []
    assert (await service.search("21")).hits == []
    with pytest.raises(AppError):
        await service.unit(uuid.uuid4())


async def test_bookmarks_are_idempotent_and_only_for_served_targets(
    session: AsyncSession,
) -> None:
    service = await _served_corpus(session)
    user = User(email="reader@example.test", password_hash=PLACEHOLDER_HASH)
    session.add(user)
    await session.flush()
    user_id = user.id  # the service commits, which expires loaded rows
    outline = await service.outline()
    ids = {i.key: i.id for i in outline.items}
    article_id, schedule_id = ids["article:21A"], ids["schedule:tenth"]
    assert article_id is not None and schedule_id is not None
    first = await service.add_bookmark(user_id, ContentType.ARTICLE, article_id)
    again = await service.add_bookmark(user_id, ContentType.ARTICLE, article_id)
    assert first.created_at == again.created_at
    await service.add_bookmark(user_id, ContentType.CONSTITUTION_NODE, schedule_id)
    assert {b.target.key for b in await service.bookmarks(user_id)} == {
        "article:21A",
        "schedule:tenth",
    }
    await service.remove_bookmark(user_id, ContentType.ARTICLE, article_id)
    await service.remove_bookmark(user_id, ContentType.ARTICLE, article_id)
    assert [b.target.key for b in await service.bookmarks(user_id)] == ["schedule:tenth"]
    with pytest.raises(AppError):
        await service.add_bookmark(user_id, ContentType.ARTICLE, uuid.uuid4())


async def test_no_explanation_is_served_until_one_is_reviewed(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    outline = await service.outline()
    assert not any(i.has_explanation for i in outline.items)
    first = next(i for i in outline.items if i.kind == "article")
    with pytest.raises(AppError):
        await service.explanation(first.id)  # type: ignore[arg-type]


def test_number_normalisation_and_order() -> None:
    assert normalise_number("article 21a") == "21A"
    assert normalise_number("Art. 243-ZI") == "243ZI"
    assert normalise_number("21 A") == "21A"
    assert normalise_number("right to life") is None
    assert sorted(["22", "21A", "239B", "21", "239AA", "239A"], key=number_key) == [
        "21",
        "21A",
        "22",
        "239A",
        "239AA",
        "239B",
    ]


async def test_the_offline_pack_holds_every_served_item(session: AsyncSession) -> None:
    service = await _served_corpus(session)
    pack = await service.offline_pack()
    assert pack.outline.edition is not None
    articles = {a.number: a for a in pack.articles}
    assert len(articles) == len(CORPUS.articles)
    assert len(pack.units) == len(CORPUS.nodes)
    texts = {r["number"]: r["official_text"] or None for r in CORPUS.articles}
    assert {n: a.official_text for n, a in articles.items()} == texts
    single = await service.article(articles["21A"].id)
    assert single == articles["21A"]
    assert pack.explanations == []
