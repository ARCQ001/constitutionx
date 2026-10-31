"""Loading the whole-Constitution extraction on a migrated database — migration 0013, ADR 0019.

Each test runs in a transaction that is rolled back. The Part III Articles are loaded first and
marked verified, as the demo database holds them, so the tests show the whole-corpus load
leaves reviewed rows — their ids, text, status and timestamps — exactly as they were. Reviewer
accounts are synthetic (``*@example.test``) or the loader's own TEST FIXTURE user.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.constitution import ArticleSourceDetail, ConstitutionNode
from app.db.models.content import Article, ContentReview
from app.db.models.enums import VerificationStatus
from app.db.models.identity import User
from scripts.constitution.load import (
    FIXTURE_EMAIL,
    LoadError,
    apply_load,
    fixture_review,
    is_test_database,
    plan_load,
    read_corpus,
)
from scripts.part_iii import load as part_iii_load
from scripts.part_iii.artifact import read_artifact
from tests.database.factories import PLACEHOLDER_HASH

CORPUS = read_corpus()
REVIEWED_AT = datetime(2026, 10, 4, 9, 54, 3, tzinfo=UTC)


async def _reviewed_part_iii(session: AsyncSession) -> dict[str, Article]:
    """The Part III Articles as the demo holds them: loaded and verified."""
    artifact = read_artifact()
    await part_iii_load.apply_load(
        session, artifact, await part_iii_load.plan_load(session, artifact)
    )
    reviewer = User(email="reviewer@example.test", password_hash=PLACEHOLDER_HASH)
    session.add(reviewer)
    await session.flush()
    await session.execute(
        update(Article).values(
            verification_status=VerificationStatus.VERIFIED,
            reviewer_id=reviewer.id,
            reviewed_at=REVIEWED_AT,
        )
    )
    rows = (await session.execute(select(Article))).scalars().all()
    return {row.number: row for row in rows}


async def test_the_whole_corpus_loads_as_drafts_and_leaves_reviewed_rows_alone(
    session: AsyncSession,
) -> None:
    before = await _reviewed_part_iii(session)
    snapshot = {n: (r.id, r.official_text, r.updated_at) for n, r in before.items()}

    plan = await plan_load(session, CORPUS)
    assert plan.ok, plan.report()
    assert sorted(plan.article_unchanged) == sorted(before)
    assert len(plan.article_inserts) == len(CORPUS.articles) - len(before)
    assert len(plan.node_inserts) == len(CORPUS.nodes)
    assert len(plan.detail_inserts) == len(CORPUS.articles)

    inserted = await apply_load(session, CORPUS, plan)
    assert len(inserted["article"]) == len(plan.article_inserts)

    after = {r.number: r for r in (await session.execute(select(Article))).scalars()}
    for number, (row_id, text, updated_at) in snapshot.items():
        row = after[number]
        assert (row.id, row.official_text, row.updated_at) == (row_id, text, updated_at)
        assert row.verification_status is VerificationStatus.VERIFIED
    new = [r for n, r in after.items() if n not in snapshot]
    assert {r.verification_status for r in new} == {VerificationStatus.DRAFT}
    assert await session.scalar(select(func.count()).select_from(ArticleSourceDetail)) == len(
        CORPUS.articles
    )


async def test_a_second_run_changes_nothing(session: AsyncSession) -> None:
    await _reviewed_part_iii(session)
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    again = await plan_load(session, CORPUS)
    assert again.ok and not again.changes, again.report()


async def test_parents_follow_the_printed_structure(session: AsyncSession) -> None:
    await _reviewed_part_iii(session)
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    nodes = {n.key: n for n in (await session.execute(select(ConstitutionNode))).scalars()}
    by_id = {n.id: n for n in nodes.values()}
    assert nodes["part:III"].parent_id is None
    assert by_id[nodes["chapter:V/I"].parent_id].key == "part:V"  # type: ignore[index]
    assert by_id[nodes["schedule_part:seventh/List_I"].parent_id].key == "schedule:seventh"  # type: ignore[index]
    detail = (
        await session.execute(
            select(ArticleSourceDetail, Article)
            .join(Article, Article.id == ArticleSourceDetail.article_id)
            .where(Article.number == "21A")
        )
    ).one()
    assert by_id[detail[0].node_id].title == "Right to Freedom"


async def test_omitted_entries_keep_their_evidence(session: AsyncSession) -> None:
    await _reviewed_part_iii(session)
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    row, detail = (
        await session.execute(
            select(Article, ArticleSourceDetail)
            .join(ArticleSourceDetail, ArticleSourceDetail.article_id == Article.id)
            .where(Article.number == "238")
        )
    ).one()
    assert row.official_text is None
    assert detail.legal_status == "omitted"
    assert detail.notes.omission_evidence is not None
    assert "Seventh Amendment" in detail.notes.omission_evidence.note


async def test_a_changed_stored_unit_is_a_conflict_and_nothing_loads(
    session: AsyncSession,
) -> None:
    await _reviewed_part_iii(session)
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    await session.execute(
        update(ConstitutionNode).where(ConstitutionNode.key == "part:III").values(title="Changed")
    )
    plan = await plan_load(session, CORPUS)
    assert not plan.ok
    assert any(c.startswith("part:III") for c in plan.conflicts)
    with pytest.raises(LoadError):
        await apply_load(session, CORPUS, plan)


async def test_the_fixture_review_marks_only_this_runs_drafts(session: AsyncSession) -> None:
    before = await _reviewed_part_iii(session)
    inserted = await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    count = await fixture_review(session, inserted)
    assert count == len(inserted["node"]) + len(inserted["article"])
    fixture = (await session.execute(select(User).where(User.email == FIXTURE_EMAIL))).scalar_one()
    reviews = (await session.execute(select(ContentReview))).scalars().all()
    assert all(r.reviewer_id == fixture.id and "TEST FIXTURE" in (r.notes or "") for r in reviews)
    for number, row in before.items():
        assert row.reviewer_id != fixture.id, number


def test_only_a_test_database_accepts_the_fixture_review() -> None:
    assert is_test_database("postgresql+asyncpg://u:p@localhost:1986/constitutionx_v3_test")
    assert not is_test_database("postgresql+asyncpg://u:p@localhost:1986/constitutionx_demo")
    assert not is_test_database("postgresql+asyncpg://u:p@localhost:1986/constitutionx")


async def test_a_changed_detail_is_refreshed_for_drafts_only(session: AsyncSession) -> None:
    await _reviewed_part_iii(session)
    await apply_load(session, CORPUS, await plan_load(session, CORPUS))
    rows = {
        a.number: a
        for a in (await session.execute(select(Article))).scalars()
        if a.number in {"3", "21"}
    }
    for number in ("3", "21"):  # a draft, and a reviewed Part III Article
        await session.execute(
            update(ArticleSourceDetail)
            .where(ArticleSourceDetail.article_id == rows[number].id)
            .values(contents_title="Stored before the extraction changed")
        )
    plan = await plan_load(session, CORPUS)
    assert plan.detail_refreshes == ["3"]
    assert plan.conflicts == ["article 21 detail (verified)"] and not plan.ok
    await session.execute(
        update(ArticleSourceDetail)
        .where(ArticleSourceDetail.article_id == rows["21"].id)
        .values(
            contents_title=next(r for r in CORPUS.articles if r["number"] == "21")["contents_title"]
        )
    )
    plan = await plan_load(session, CORPUS)
    assert plan.ok and plan.detail_refreshes == ["3"]
    await apply_load(session, CORPUS, plan)
    assert (await plan_load(session, CORPUS)).changes is False
