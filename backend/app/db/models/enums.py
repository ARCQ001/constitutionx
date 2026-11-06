"""Native PostgreSQL enums shared across §10 sections — P3-D7, P3-D8.

Only vocabularies §10 spells out as ``ENUM(...)`` are enums, one PostgreSQL type
per vocabulary. The Scenario Engine's and Role Play's own enums live in their
modules and are separate types even where the values coincide (REQ-MOD-003).

``content_type`` has no value list in §10. Its values are §10 table names
(REQ-DOC-007), one for each entity a ``content_type`` column must be able to
name (ADR 0010, P3-D7). **Role Play is omitted** until the specification says
whether it means ``role`` or ``role_play_scenario`` (ADR 0010, C2 / A3); adding
the value later is a non-destructive migration.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum


def pg_enum(enum: type[StrEnum], name: str) -> Enum:
    """A native PostgreSQL enum storing the members' values, not their names."""
    return Enum(
        enum,
        name=name,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    DELETION_REQUESTED = "deletion_requested"


class DevicePlatform(StrEnum):
    ANDROID = "android"
    IOS = "ios"


class ContentType(StrEnum):
    ARTICLE = "article"
    CASE = "case"
    INSTITUTION = "institution"
    CONCEPT = "concept"
    LEARNING_MODULE = "learning_module"
    VISUAL_MODULE = "visual_module"
    VIDEO = "video"
    VIDEO_CAPTION = "video_caption"
    VIDEO_TRANSCRIPT = "video_transcript"
    QUESTION = "question"
    SCENARIO = "scenario"
    QUIZ = "quiz"
    ROLE = "role"  # migration 0009, ADR 0015
    ROLE_PLAY_SCENARIO = "role_play_scenario"  # migration 0009, ADR 0015
    SCENARIO_RULE = "scenario_rule"  # proposed D7 (migration 0011)
    CONSTITUTION_NODE = "constitution_node"  # proposed, migration 0013 (ADR 0019)
    ARTICLE_EXPLANATION = "article_explanation"  # proposed, migration 0013 (ADR 0019)
    NODE_EXPLANATION = "node_explanation"  # proposed, migration 0013 (ADR 0019)
    AMENDMENT_ACT = "amendment_act"  # proposed, migration 0014
    AMENDMENT_ACT_SECTION = "amendment_act_section"  # proposed, migration 0014


class ProgressStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class SourceType(StrEnum):
    CONSTITUTION = "constitution"
    AMENDMENT = "amendment"
    JUDGMENT = "judgment"
    OFFICIAL_PUBLICATION = "official_publication"
    PRODUCED_MEDIA = "produced_media"


class ReviewAction(StrEnum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"
    SUPERSEDED = "superseded"


class VerificationStatus(StrEnum):
    """§12 (REQ-CNT-002) — the verification state machine's states."""

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    VERIFIED = "verified"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    RETIRED = "retired"


class RelationType(StrEnum):
    EXPLAINS = "explains"
    RELATED = "related"
    CITED_BY = "cited_by"
    VISUALIZED_BY = "visualized_by"
    TESTED_BY = "tested_by"
    APPLIES_TO = "applies_to"


class VisualModuleType(StrEnum):
    """§10.3 — exactly the diagram types of REQ-VIS-003."""

    FLOWCHART = "flowchart"
    HIERARCHY = "hierarchy"
    RELATIONSHIP_MAP = "relationship_map"
    PROCESS = "process"
    TIMELINE = "timeline"
    COMPARISON = "comparison"
    CONCEPT_MAP = "concept_map"
    DECISION_TREE = "decision_tree"
    POWER_MAP = "power_map"
    ARTICLE_GRAPH = "article_graph"


class ProcessingStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class CaptionFormat(StrEnum):
    VTT = "vtt"
    SRT = "srt"


class QuizStatus(StrEnum):
    DRAFT = "draft"
    REVIEW = "review"
    PUBLISHED = "published"


class QuestionType(StrEnum):
    MCQ = "mcq"
    TRUE_FALSE = "true_false"
    SCENARIO = "scenario"
    ARTICLE_MATCH = "article_match"
    INSTITUTION_MATCH = "institution_match"
    CONCEPT_MATCH = "concept_match"
    VISUAL_INTERPRETATION = "visual_interpretation"
    VIDEO_INTERPRETATION = "video_interpretation"
    ROLE_PLAY_DECISION = "role_play_decision"


class IdempotencyEndpoint(StrEnum):
    """§9.5: the endpoint scope of a durable idempotency record (migration 0008)."""

    PROGRESS_EVENTS = "progress.events"
    QUIZ_ATTEMPTS = "quiz.attempts"
    ROLE_PLAY_DECISIONS = "role_play.decisions"  # migration 0009, ADR 0015


class QuestionOrigin(StrEnum):
    HUMAN = "human"
    AI_GENERATED = "ai_generated"


# One SQLAlchemy type object per PostgreSQL enum type.
USER_STATUS = pg_enum(UserStatus, "user_status")
DEVICE_PLATFORM = pg_enum(DevicePlatform, "device_platform")
CONTENT_TYPE = pg_enum(ContentType, "content_type")
PROGRESS_STATUS = pg_enum(ProgressStatus, "progress_status")
SOURCE_TYPE = pg_enum(SourceType, "source_type")
REVIEW_ACTION = pg_enum(ReviewAction, "review_action")
VERIFICATION_STATUS = pg_enum(VerificationStatus, "verification_status")
RELATION_TYPE = pg_enum(RelationType, "relation_type")
VISUAL_MODULE_TYPE = pg_enum(VisualModuleType, "visual_module_type")
PROCESSING_STATUS = pg_enum(ProcessingStatus, "video_processing_status")
CAPTION_FORMAT = pg_enum(CaptionFormat, "caption_format")
QUIZ_STATUS = pg_enum(QuizStatus, "quiz_status")
QUESTION_TYPE = pg_enum(QuestionType, "question_type")
QUESTION_ORIGIN = pg_enum(QuestionOrigin, "question_origin")
IDEMPOTENCY_ENDPOINT = pg_enum(IdempotencyEndpoint, "idempotency_endpoint")
