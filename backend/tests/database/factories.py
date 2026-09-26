"""Minimal valid rows for database tests.

Every value is synthetic: no constitutional content (REQ-AGT-003), no real
credential, and a fresh random suffix wherever §10 requires uniqueness.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.db.models.content import Article, ContentSource
from app.db.models.enums import CaptionFormat, ProcessingStatus, VerificationStatus
from app.db.models.identity import User
from app.db.models.quiz import Question, Quiz
from app.db.models.role_play import (
    DecisionNode,
    DecisionOption,
    DecisionOutcome,
    Role,
    RolePlayScenario,
)
from app.db.models.scenario import Scenario, ScenarioRule
from app.db.models.video import Video, VideoCaption, VideoTranscript
from app.db.models.visual import VisualEdge, VisualModule, VisualNode
from app.schemas.jsonb.citation import Citation, CitationList
from app.schemas.jsonb.media import Rendition, RenditionList, TranscriptSegments
from app.schemas.jsonb.quiz import CorrectAnswer, OptionIdsAnswer
from app.schemas.jsonb.scenario import RuleCondition

# Not a hash of anything: user.password_hash is NOT NULL, and Phase 3 has no auth.
PLACEHOLDER_HASH = "".join(["placeholder", "-", "not", "-", "a", "-", "hash"])
DRAFT = VerificationStatus.DRAFT


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


async def add[RowT: Base](session: AsyncSession, row: RowT) -> RowT:
    session.add(row)
    await session.flush()
    return row


async def user(session: AsyncSession) -> User:
    return await add(
        session, User(email=f"{unique('user')}@example.test", password_hash=PLACEHOLDER_HASH)
    )


async def source(session: AsyncSession) -> ContentSource:
    return await add(
        session,
        ContentSource(
            authority="Fixture authority",
            document=unique("fixture-document"),
            version="1.0",
            licence_note="Synthetic test fixture",
        ),
    )


def citation(source_id: uuid.UUID) -> Citation:
    return Citation(
        citation_id=uuid.uuid4(),
        chunk_id="fixture-chunk",
        source_id=source_id,
        document="Fixture document",
        authority="Fixture authority",
        version="1.0",
        article=None,
        part=None,
        clause=None,
        page=None,
        media_id=None,
        start_seconds=None,
        effective_date=None,
    )


async def article(session: AsyncSession, **overrides: object) -> Article:
    values: dict[str, object] = {
        "number": unique("fixture"),
        "source_id": (await source(session)).id,
        "verification_status": DRAFT,
    }
    return await add(session, Article(**{**values, **overrides}))


async def video(session: AsyncSession) -> Video:
    return await add(
        session,
        Video(
            storage_provider="fixture",
            storage_key=unique("videos/fixture"),
            hls_manifest_key="fixture.m3u8",
            thumbnail_key="fixture.jpg",
            duration_seconds=60,
            renditions=RenditionList(
                renditions=[
                    Rendition(
                        label="720p",
                        width=1280,
                        height=720,
                        bitrate_kbps=2500,
                        codec="h264",
                        storage_key="fixture/720p",
                    )
                ]
            ),
            default_language="en",
            version="1",
            source_id=(await source(session)).id,
            processing_status=ProcessingStatus.UPLOADED,
            verification_status=DRAFT,
        ),
    )


async def video_children(session: AsyncSession, video_id: uuid.UUID) -> None:
    await add(
        session,
        VideoCaption(
            video_id=video_id,
            language="en",
            format=CaptionFormat.VTT,
            storage_key="fixture.vtt",
            is_auto_generated=False,
            verification_status=DRAFT,
        ),
    )
    await add(
        session,
        VideoTranscript(
            video_id=video_id,
            language="en",
            segments=TranscriptSegments(segments=[]),
            verification_status=DRAFT,
        ),
    )


@dataclass
class VisualGraph:
    module: VisualModule
    first: VisualNode
    second: VisualNode
    edge: VisualEdge


async def visual_graph(session: AsyncSession) -> VisualGraph:
    module = await add(
        session,
        VisualModule(source_id=(await source(session)).id, verification_status=DRAFT),
    )
    first = await add(
        session, VisualNode(visual_module_id=module.id, text_alternative="First node")
    )
    second = await add(
        session, VisualNode(visual_module_id=module.id, text_alternative="Second node")
    )
    edge = await add(
        session,
        VisualEdge(
            visual_module_id=module.id,
            source_node_id=first.id,
            target_node_id=second.id,
            relation_type="leads_to",
        ),
    )
    return VisualGraph(module, first, second, edge)


async def scenario_with_rule(session: AsyncSession) -> tuple[Scenario, ScenarioRule]:
    content = await source(session)
    scenario = await add(session, Scenario(source_id=content.id))
    rule = await add(
        session,
        ScenarioRule(
            scenario_id=scenario.id,
            condition=RuleCondition(all=[], any=[]),
            citation=citation(content.id),
        ),
    )
    return scenario, rule


@dataclass
class RolePlayTree:
    role: Role
    scenario: RolePlayScenario
    start: DecisionNode
    end: DecisionNode
    option: DecisionOption
    outcome: DecisionOutcome


async def role_play_tree(session: AsyncSession) -> RolePlayTree:
    role = await add(
        session, Role(name=unique("fixture-role"), source_id=(await source(session)).id)
    )
    scenario = await add(session, RolePlayScenario(role_id=role.id))
    start = await add(session, DecisionNode(scenario_id=scenario.id))
    end = await add(session, DecisionNode(scenario_id=scenario.id, is_terminal=True))
    option = await add(session, DecisionOption(node_id=start.id))
    outcome = await add(
        session,
        DecisionOutcome(
            option_id=option.id,
            explanation="Fixture explanation",
            consequence="Fixture consequence",
            next_node_id=end.id,
            citations=CitationList(citations=[]),
        ),
    )
    return RolePlayTree(role, scenario, start, end, option, outcome)


async def quiz_with_question(session: AsyncSession) -> tuple[Quiz, Question]:
    quiz = await add(session, Quiz())
    question = await add(
        session,
        Question(
            quiz_id=quiz.id,
            correct_answer=CorrectAnswer(OptionIdsAnswer(option_ids=["a"])),
            explanation="Fixture explanation",
            verification_status=DRAFT,
        ),
    )
    return quiz, question
