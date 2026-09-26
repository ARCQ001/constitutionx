"""Constraint behaviour in PostgreSQL — REQ-XP-001, REQ-QZ-005, REQ-A11Y-004,
REQ-DB-001, REQ-DB-005, REQ-CNT-002; ADR 0010 (option B, A5).

Each test makes a write the schema must refuse and checks that the database —
not the application — refuses it, naming the constraint.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import Article, ContentRelation
from app.db.models.enums import ContentType, RelationType
from app.db.models.identity import User, UserProgress, XpEvent
from app.db.models.quiz import QuizAttempt
from app.db.models.video import Video
from app.db.models.visual import VisualEdge, VisualNode
from tests.database import factories

Action = Callable[[], Awaitable[object]]


async def _refused(session: AsyncSession, action: Action) -> str:
    """Run ``action`` in a savepoint; it must fail. Returns the database's message."""
    with pytest.raises(IntegrityError) as excinfo:
        async with session.begin_nested():
            await action()
    return str(excinfo.value.orig)


async def test_email_is_unique_regardless_of_case(session: AsyncSession) -> None:
    """``user.email`` is CITEXT UNIQUE (§10.1)."""
    first = await factories.user(session)

    message = await _refused(
        session,
        lambda: factories.add(
            session,
            User(email=first.email.upper(), password_hash=factories.PLACEHOLDER_HASH),
        ),
    )
    assert "uq_user_email" in message


async def test_one_xp_award_per_idempotency_key(session: AsyncSession) -> None:
    """REQ-XP-001: UNIQUE (user_id, idempotency_key) — the ledger's double-award guard."""
    user = await factories.user(session)
    await factories.add(session, XpEvent(user_id=user.id, xp_amount=10, idempotency_key="k"))

    message = await _refused(
        session,
        lambda: factories.add(session, XpEvent(user_id=user.id, xp_amount=10, idempotency_key="k")),
    )
    assert "uq_xp_event_user_id_idempotency_key" in message


async def test_the_same_key_is_fine_for_another_user(session: AsyncSession) -> None:
    for _ in range(2):
        user = await factories.user(session)
        await factories.add(session, XpEvent(user_id=user.id, xp_amount=5, idempotency_key="k"))


@pytest.mark.parametrize("amount", [0, -5])
async def test_xp_amount_must_be_positive(session: AsyncSession, amount: int) -> None:
    user = await factories.user(session)

    message = await _refused(
        session,
        lambda: factories.add(
            session, XpEvent(user_id=user.id, xp_amount=amount, idempotency_key="k")
        ),
    )
    assert "ck_xp_event_xp_amount_positive" in message


async def test_xp_total_cannot_go_negative(session: AsyncSession) -> None:
    user = await factories.user(session)

    message = await _refused(
        session, lambda: factories.add(session, UserProgress(user_id=user.id, xp_total=-1))
    )
    assert "ck_user_progress_xp_total_non_negative" in message


async def test_one_attempt_per_idempotency_key(session: AsyncSession) -> None:
    """REQ-QZ-005: attempts are idempotent per (user_id, idempotency_key)."""
    user = await factories.user(session)
    quiz, _ = await factories.quiz_with_question(session)
    await factories.add(session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k"))

    message = await _refused(
        session,
        lambda: factories.add(
            session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k")
        ),
    )
    assert "uq_quiz_attempt_user_id_idempotency_key" in message


async def test_video_duration_must_be_positive(session: AsyncSession) -> None:
    video = await factories.video(session)

    message = await _refused(
        session,
        lambda: session.execute(
            update(Video).where(Video.id == video.id).values(duration_seconds=0)
        ),
    )
    assert "ck_video_duration_positive" in message


async def test_an_edge_cannot_join_a_node_to_itself(session: AsyncSession) -> None:
    graph = await factories.visual_graph(session)

    message = await _refused(
        session,
        lambda: factories.add(
            session,
            VisualEdge(
                visual_module_id=graph.module.id,
                source_node_id=graph.first.id,
                target_node_id=graph.first.id,
                relation_type="loops",
            ),
        ),
    )
    assert "ck_visual_edge_distinct_nodes" in message


async def test_a_node_must_have_a_text_alternative(session: AsyncSession) -> None:
    """REQ-A11Y-004: ``text_alternative`` is NOT NULL (blank text: stage 12)."""
    graph = await factories.visual_graph(session)

    message = await _refused(
        session,
        lambda: session.execute(
            insert(VisualNode).values(visual_module_id=graph.module.id, text_alternative=None)
        ),
    )
    assert "text_alternative" in message


async def test_verification_status_has_no_default(session: AsyncSession) -> None:
    """ADR 0010 A5(iv): NOT NULL with no default — every writer must choose a state."""
    content_source = await factories.source(session)

    message = await _refused(
        session,
        lambda: session.execute(
            insert(Article).values(number="fixture", source_id=content_source.id)
        ),
    )
    assert "verification_status" in message


async def test_a_graph_edge_is_stored_once(session: AsyncSession) -> None:
    """REQ-DB-005: one ``content_relation`` row per edge."""
    first, second = await factories.article(session), await factories.article(session)
    edge = {
        "from_type": ContentType.ARTICLE,
        "from_id": first.id,
        "to_type": ContentType.ARTICLE,
        "to_id": second.id,
        "relation_type": RelationType.RELATED,
    }
    await factories.add(session, ContentRelation(**edge))

    message = await _refused(session, lambda: factories.add(session, ContentRelation(**edge)))
    assert "uq_content_relation_edge" in message


async def test_database_defaults_apply(session: AsyncSession) -> None:
    """§10 defaults (``status`` active, counters 0/1) and generated id and timestamps."""
    user = await factories.user(session)
    progress = await factories.add(session, UserProgress(user_id=user.id))
    await session.refresh(user)
    await session.refresh(progress)

    assert user.status == "active"
    assert user.timezone_offset_minutes == 0
    assert (progress.xp_total, progress.level, progress.streak_days) == (0, 1, 0)
    assert user.id is not None
    assert user.created_at is not None
    assert user.updated_at is not None


async def test_updated_at_moves_on_every_update(session: AsyncSession) -> None:
    """``updated_at`` is refreshed by the update itself, not left to the caller."""
    past = datetime(2000, 1, 1, tzinfo=UTC)
    user = await factories.user(session)
    await session.execute(update(User).where(User.id == user.id).values(updated_at=past))

    await session.execute(update(User).where(User.id == user.id).values(display_name="Renamed"))
    updated = await session.scalar(select(User.updated_at).where(User.id == user.id))

    assert updated is not None
    assert updated > past
