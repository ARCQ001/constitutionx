"""ON DELETE behaviour in PostgreSQL — REQ-DB-002, REQ-ACC-004 / REQ-ACC-005 /
REQ-ACC-007 (schema part only), REQ-CNT-005; ADR 0010 P3-D9, P3-D4 and C1.

Deletes run as plain SQL ``DELETE`` statements, so what is tested is the
database's own foreign-key behaviour, not any ORM cascade. Account purge itself
is Phase 4; this proves the schema it will rely on.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.db.models import Base
from app.db.models.ai_teacher import (
    AiMessage,
    AiMessageRole,
    AiReport,
    AiThread,
    PageTextStatus,
    UserDocument,
    UserDocumentChunk,
    UserDocumentPage,
    UserDocumentStatus,
)
from app.db.models.content import Article, ContentReview, ContentSource
from app.db.models.enums import ContentType, IdempotencyEndpoint, ProgressStatus, ReviewAction
from app.db.models.identity import (
    Achievement,
    Bookmark,
    DeviceToken,
    ProgressItem,
    RefreshToken,
    RequestIdempotency,
    User,
    UserAchievement,
    UserProgress,
    XpEvent,
)
from app.db.models.quiz import Answer, Question, Quiz, QuizAttempt
from app.db.models.role_play import (
    DecisionNode,
    DecisionOption,
    DecisionOutcome,
    Role,
    RolePlayScenario,
    RolePlaySession,
    RolePlayStep,
)
from app.db.models.scenario import Scenario, ScenarioOutcome, ScenarioRule, ScenarioSession
from app.db.models.video import Video, VideoCaption, VideoProgress, VideoTranscript
from app.db.models.visual import VisualEdge, VisualModule, VisualNode
from tests.database import factories


async def _count(session: AsyncSession, model: type[Base], *where: ColumnElement[bool]) -> int:
    query = select(func.count()).select_from(model).where(*where)
    return int((await session.execute(query)).scalar_one())


async def _refused(session: AsyncSession, model: type[Base], row_id: uuid.UUID) -> str:
    table = model.__table__
    with pytest.raises(IntegrityError) as excinfo:
        async with session.begin_nested():
            await session.execute(delete(model).where(table.c.id == row_id))
    return str(excinfo.value.orig)


async def _user_with_everything(session: AsyncSession) -> User:
    """One user with a row in every table §10 keys to a user (REQ-ACC-004)."""
    user = await factories.user(session)
    uid = user.id
    achievement = await factories.add(session, Achievement(code=factories.unique("fixture")))
    video = await factories.video(session)
    scenario, _ = await factories.scenario_with_rule(session)
    tree = await factories.role_play_tree(session)
    quiz, question = await factories.quiz_with_question(session)
    rows: list[Base] = [
        RefreshToken(user_id=uid, jti=uuid.uuid4()),
        DeviceToken(user_id=uid, token=factories.unique("device")),
        UserProgress(user_id=uid),
        XpEvent(user_id=uid, xp_amount=10, idempotency_key="k"),
        ProgressItem(
            user_id=uid,
            content_type=ContentType.VIDEO,
            content_id=video.id,
            status=ProgressStatus.IN_PROGRESS,
        ),
        UserAchievement(user_id=uid, achievement_id=achievement.id),
        Bookmark(user_id=uid, content_type=ContentType.VIDEO, content_id=video.id),
        VideoProgress(user_id=uid, video_id=video.id),
        ScenarioSession(user_id=uid, scenario_id=scenario.id),
    ]
    for row in rows:
        await factories.add(session, row)
    play = await factories.add(
        session,
        RolePlaySession(user_id=uid, scenario_id=tree.scenario.id, current_node_id=tree.start.id),
    )
    await factories.add(
        session, RolePlayStep(session_id=play.id, node_id=tree.start.id, option_id=tree.option.id)
    )
    attempt = await factories.add(
        session, QuizAttempt(user_id=uid, quiz_id=quiz.id, idempotency_key="k")
    )
    await factories.add(session, Answer(attempt_id=attempt.id, question_id=question.id))
    await factories.add(
        session,
        RequestIdempotency(  # spec v3.4 (migration 0008): the attempt's durable record
            user_id=uid,
            endpoint=IdempotencyEndpoint.QUIZ_ATTEMPTS,
            idempotency_key="fixture-key-0001",
            payload_fingerprint="0" * 64,
            content_type=ContentType.QUIZ,
            content_id=quiz.id,
            quiz_attempt_id=attempt.id,
            xp_awarded=0,
            xp_total=0,
            streak_days=0,
        ),
    )
    # §10.8 (spec v3.5, migration 0010): conversations, a document with a page and a chunk,
    # and a report.
    thread = await factories.add(session, AiThread(user_id=uid, title="Fixture thread"))
    message = await factories.add(
        session,
        AiMessage(thread_id=thread.id, user_id=uid, role=AiMessageRole.ASSISTANT, content="x"),
    )
    await factories.add(session, AiReport(user_id=uid, message_id=message.id, reason="x"))
    document = await factories.add(
        session,
        UserDocument(
            user_id=uid,
            filename="fixture.pdf",
            sha256="0" * 64,
            byte_size=1,
            status=UserDocumentStatus.READY,
            retain_until=datetime(2026, 11, 16, tzinfo=UTC),
        ),
    )
    await factories.add(
        session,
        UserDocumentPage(
            document_id=document.id, page_number=1, text_status=PageTextStatus.TEXT, char_count=1
        ),
    )
    await factories.add(
        session,
        UserDocumentChunk(
            chunk_id=factories.unique("chunk"),
            document_id=document.id,
            user_id=uid,
            chunk_index=0,
            page_from=1,
            page_to=1,
            text="x",
            token_count=1,
        ),
    )
    return user


async def test_deleting_a_user_removes_every_row_keyed_to_them(session: AsyncSession) -> None:
    """REQ-ACC-004 / REQ-ACC-007: after deletion no table holds that user_id."""
    user = await _user_with_everything(session)
    user_tables = [table for table in Base.metadata.sorted_tables if "user_id" in table.columns]
    # §10's 11, request_idempotency (v3.4, 0008) and §10.8's five user-keyed tables (v3.5, 0010)
    assert len(user_tables) == 17
    for user_table in user_tables:  # the fixture really wrote a row to every one of them
        present = await session.execute(
            select(func.count()).select_from(user_table).where(user_table.c.user_id == user.id)
        )
        assert present.scalar_one() >= 1, user_table.name

    await session.execute(delete(User).where(User.id == user.id))

    for user_table in user_tables:
        remaining = await session.execute(
            select(func.count()).select_from(user_table).where(user_table.c.user_id == user.id)
        )
        assert remaining.scalar_one() == 0, user_table.name
    assert await _count(session, RolePlayStep) == 0  # via role_play_session
    assert await _count(session, Answer) == 0  # via quiz_attempt
    assert await _count(session, UserDocumentPage) == 0  # via user_document


async def test_deleting_a_user_leaves_content_alone(session: AsyncSession) -> None:
    """REQ-ACC-005: content is not user data."""
    user = await _user_with_everything(session)
    content = [Achievement, Video, Scenario, RolePlayScenario, Quiz, Question, ContentSource]
    before = {model: await _count(session, model) for model in content}

    await session.execute(delete(User).where(User.id == user.id))

    assert {model: await _count(session, model) for model in content} == before


async def test_a_reviewer_cannot_be_deleted(session: AsyncSession) -> None:
    """P3-D4: reviewer_id → user is RESTRICT. This conflicts with account purge;
    recorded, unresolved, as ADR 0010 C1 — to be settled before Phase 4 purge work."""
    reviewer = await factories.user(session)
    article = await factories.article(session, reviewer_id=reviewer.id)
    await factories.add(
        session,
        ContentReview(
            content_type=ContentType.ARTICLE,
            content_id=article.id,
            reviewer_id=reviewer.id,
            action=ReviewAction.SUBMITTED,
        ),
    )

    message = await _refused(session, User, reviewer.id)

    assert "_reviewer_id_user" in message
    assert await _count(session, User, User.id == reviewer.id) == 1


async def test_referenced_content_cannot_be_deleted(session: AsyncSession) -> None:
    """REQ-CNT-005: content is superseded, never deleted from under a reference."""
    article = await factories.article(session)

    message = await _refused(session, ContentSource, article.source_id)

    assert "fk_article_source_id_content_source" in message


async def test_a_diagram_goes_with_its_module(session: AsyncSession) -> None:
    graph = await factories.visual_graph(session)

    await session.execute(delete(VisualModule).where(VisualModule.id == graph.module.id))

    assert await _count(session, VisualNode, VisualNode.visual_module_id == graph.module.id) == 0
    assert await _count(session, VisualEdge, VisualEdge.id == graph.edge.id) == 0


async def test_an_edge_goes_with_either_node(session: AsyncSession) -> None:
    graph = await factories.visual_graph(session)

    await session.execute(delete(VisualNode).where(VisualNode.id == graph.second.id))

    assert await _count(session, VisualEdge, VisualEdge.id == graph.edge.id) == 0


async def test_captions_and_transcripts_go_with_their_video(session: AsyncSession) -> None:
    video = await factories.video(session)
    await factories.video_children(session, video.id)

    await session.execute(delete(Video).where(Video.id == video.id))

    assert await _count(session, VideoCaption, VideoCaption.video_id == video.id) == 0
    assert await _count(session, VideoTranscript, VideoTranscript.video_id == video.id) == 0


async def test_rules_and_outcomes_go_with_their_scenario(session: AsyncSession) -> None:
    scenario, rule = await factories.scenario_with_rule(session)
    await factories.add(session, ScenarioOutcome(scenario_id=scenario.id, rule_id=rule.id))

    await session.execute(delete(Scenario).where(Scenario.id == scenario.id))

    assert await _count(session, ScenarioRule, ScenarioRule.scenario_id == scenario.id) == 0
    assert await _count(session, ScenarioOutcome, ScenarioOutcome.scenario_id == scenario.id) == 0


async def test_a_role_play_tree_deletes_once_its_links_are_cleared(session: AsyncSession) -> None:
    """P3-D9: next_node_id is NO ACTION. PostgreSQL runs cascades as nested trigger
    queries, so a single DELETE of the role is refused while an outcome still links
    two nodes of the tree (ADR 0010). Content is superseded, not deleted
    (REQ-CNT-005); when a tree must go, its links are cleared first."""
    tree = await factories.role_play_tree(session)

    await session.execute(
        update(DecisionOutcome)
        .where(DecisionOutcome.id == tree.outcome.id)
        .values(next_node_id=None)
    )
    await session.execute(delete(Role).where(Role.id == tree.role.id))

    assert await _count(session, DecisionNode, DecisionNode.scenario_id == tree.scenario.id) == 0
    assert await _count(session, DecisionOption, DecisionOption.id == tree.option.id) == 0
    assert await _count(session, DecisionOutcome, DecisionOutcome.id == tree.outcome.id) == 0


async def test_a_node_another_outcome_leads_to_cannot_be_deleted_alone(
    session: AsyncSession,
) -> None:
    tree = await factories.role_play_tree(session)

    message = await _refused(session, DecisionNode, tree.end.id)

    assert "fk_decision_outcome_next_node_id_decision_node" in message


async def test_content_a_user_is_playing_cannot_be_deleted(session: AsyncSession) -> None:
    """User data → content is RESTRICT (a session holds its current node)."""
    tree = await factories.role_play_tree(session)
    user = await factories.user(session)
    await factories.add(
        session,
        RolePlaySession(
            user_id=user.id, scenario_id=tree.scenario.id, current_node_id=tree.start.id
        ),
    )

    message = await _refused(session, RolePlayScenario, tree.scenario.id)

    assert "fk_role_play_session_" in message


async def test_a_quiz_with_attempts_cannot_be_deleted(session: AsyncSession) -> None:
    quiz, _ = await factories.quiz_with_question(session)
    user = await factories.user(session)
    await factories.add(session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k"))

    message = await _refused(session, Quiz, quiz.id)

    assert "fk_quiz_attempt_quiz_id_quiz" in message


async def test_a_question_goes_with_its_quiz(session: AsyncSession) -> None:
    quiz, question = await factories.quiz_with_question(session)

    await session.execute(delete(Quiz).where(Quiz.id == quiz.id))

    assert await _count(session, Question, Question.id == question.id) == 0


async def test_an_achievement_a_user_holds_cannot_be_deleted(session: AsyncSession) -> None:
    user = await factories.user(session)
    achievement = await factories.add(session, Achievement(code=factories.unique("fixture")))
    await factories.add(session, UserAchievement(user_id=user.id, achievement_id=achievement.id))

    message = await _refused(session, Achievement, achievement.id)

    assert "fk_user_achievement_achievement_id_achievement" in message


async def test_reviewed_content_keeps_its_review_history(session: AsyncSession) -> None:
    """content_review has no FK to the content it reviews (polymorphic, like the graph)."""
    article = await factories.article(session)
    reviewer = await factories.user(session)
    await factories.add(
        session,
        ContentReview(
            content_type=ContentType.ARTICLE, content_id=article.id, reviewer_id=reviewer.id
        ),
    )

    await session.execute(delete(Article).where(Article.id == article.id))

    assert await _count(session, ContentReview, ContentReview.content_id == article.id) == 1
