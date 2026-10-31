"""§10.3 diagrams, §10.4 video, §10.5 Scenario Engine, §10.6 Role Play, §10.7 Quiz."""

from __future__ import annotations

from tests.schema_spec.spec import Table, governance, jsonb, opt, ref, req

TABLES: dict[str, Table] = {
    # ------------------------------------------------------------------ §10.3
    "visual_module": Table(
        columns={
            "title": opt("text"),
            "description": opt("text"),
            "type": opt("visual_module_type"),
            "topic": opt("text"),
            "version": opt("text"),
            **governance(),
        },
    ),
    "visual_node": Table(
        columns={
            "visual_module_id": ref("visual_module", "CASCADE"),
            "title": opt("text"),
            "description": opt("text"),
            "node_type": opt("text"),
            "position": jsonb("NodePosition"),
            "text_alternative": req("text"),  # REQ-A11Y-004
            "related_content_type": opt("content_type"),
            "related_content_id": opt("uuid"),
            "order_index": opt("int4"),
        },
    ),
    "visual_edge": Table(
        columns={
            "visual_module_id": ref("visual_module", "CASCADE"),
            "source_node_id": ref("visual_node", "CASCADE"),
            "target_node_id": ref("visual_node", "CASCADE"),
            "relation_type": req("text"),
            "label": opt("text"),
        },
        checks=("source_node_id <> target_node_id",),
    ),
    # ------------------------------------------------------------------ §10.4
    "video": Table(
        columns={
            "title": opt("text"),
            "description": opt("text"),
            "topic": opt("text"),
            "storage_provider": req("text"),
            "storage_key": req("text"),
            "hls_manifest_key": req("text"),
            "thumbnail_key": req("text"),
            "duration_seconds": req("int4"),
            "renditions": jsonb("RenditionList", nullable=False),
            "aspect_ratio": opt("text"),
            "size_bytes": opt("int8"),
            "checksum": opt("text"),
            "default_language": req("text"),
            "has_captions": req("bool", default="false"),
            "version": req("text"),
            "processing_status": req("video_processing_status"),
            **governance(),
            "supersedes_id": opt("uuid"),  # plain UUID, no FK (P3-D10)
            "superseded_by_id": opt("uuid"),
            "visual_module_id": ref("visual_module", "RESTRICT", nullable=True),
        },
        checks=("duration_seconds > 0",),
        indexes={
            "ix_video_topic": ("topic",),
            "ix_video_processing_status": ("processing_status",),
            "ix_video_verification_status": ("verification_status",),
        },
    ),
    "video_caption": Table(
        columns={
            "video_id": ref("video", "CASCADE"),
            "language": req("text"),
            "format": req("caption_format"),
            "storage_key": req("text"),
            "is_auto_generated": req("bool"),
            "verification_status": req("verification_status"),
        },
        unique=(("video_id", "language", "format"),),
    ),
    "video_transcript": Table(
        columns={
            "video_id": ref("video", "CASCADE"),
            "language": req("text"),
            "storage_key": opt("text"),
            "segments": jsonb("TranscriptSegments", nullable=False),
            "is_auto_generated": opt("bool"),
            "verification_status": req("verification_status"),
        },
        unique=(("video_id", "language"),),
    ),
    "video_progress": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "video_id": ref("video", "CASCADE"),
            "position_seconds": req("int4", default="0"),
            "watched_seconds": req("int4", default="0"),
            "max_position_seconds": req("int4", default="0"),
            "completed": req("bool", default="false"),
            "completed_at": opt("timestamptz"),
            "last_watched_at": opt("timestamptz"),
            # Proposed migration 0012 (owner review pending)
            "last_session_at": opt("timestamptz"),
            "last_report_seq": opt("int4"),
        },
        unique=(("user_id", "video_id"),),
        indexes={"ix_video_progress_user_id_last_watched_at": ("user_id", "last_watched_at DESC")},
    ),
    # ------------------------------------------------------------------ §10.5
    "scenario": Table(
        columns={
            "title": opt("text"),
            "description": opt("text"),
            "category": opt("text"),
            "difficulty": opt("scenario_difficulty"),
            "initial_context": opt("text"),
            "source_id": ref("content_source", "RESTRICT"),
            "version": opt("text"),
            # Review (proposed D7, migration 0011)
            "verification_status": req(
                "verification_status", default="'draft'::verification_status"
            ),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
            "supersedes_id": ref("scenario", "RESTRICT", nullable=True),
        },
    ),
    "scenario_rule": Table(
        columns={
            "scenario_id": ref("scenario", "CASCADE"),
            "condition": jsonb("RuleCondition", nullable=False),
            "action": opt("text"),
            "status": opt("scenario_rule_status"),
            "explanation": opt("text"),
            "citation": jsonb("Citation", nullable=False),
            "required_facts": jsonb("RequiredFacts"),
            "priority": req("int4", default="100"),
            "version": opt("text"),
            "effective_date": opt("date"),
            # Review (proposed D7, migration 0011)
            "verification_status": req(
                "verification_status", default="'draft'::verification_status"
            ),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
        },
    ),
    "scenario_outcome": Table(
        columns={
            "scenario_id": ref("scenario", "CASCADE"),
            "rule_id": ref("scenario_rule", "CASCADE"),
            "outcome": opt("text"),
            "consequence": opt("text"),
            "next_step": opt("text"),
        },
    ),
    "scenario_session": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "scenario_id": ref("scenario", "RESTRICT", nullable=True),
            "input_text": opt("text"),
            "extracted_facts": jsonb("FactSet"),
            "result": jsonb("ScenarioResult"),
        },
    ),
    # ------------------------------------------------------------------ §10.6
    "role": Table(
        columns={
            "name": req("text"),
            "description": opt("text"),
            "constitutional_basis": opt("text"),
            "powers": jsonb("PowerList"),
            "limitations": jsonb("LimitationList"),
            "source_id": ref("content_source", "RESTRICT"),
            # Review (migration 0009, ADR 0015)
            "verification_status": req(
                "verification_status", default="'draft'::verification_status"
            ),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
        },
        unique=(("name",),),
    ),
    "role_play_scenario": Table(
        columns={
            "role_id": ref("role", "CASCADE"),
            "title": opt("text"),
            "description": opt("text"),
            "initial_state": jsonb("RoleplayState"),
            # Review and versioning (migration 0009, ADR 0015)
            "verification_status": req(
                "verification_status", default="'draft'::verification_status"
            ),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
            "version": req("text", default="'1'::text"),
            "supersedes_id": ref("role_play_scenario", "RESTRICT", nullable=True),
        },
        unique=(("role_id", "title", "version"),),
    ),
    "decision_node": Table(
        columns={
            "scenario_id": ref("role_play_scenario", "CASCADE"),
            "state": jsonb("RoleplayState"),
            "situation": opt("text"),
            "is_terminal": opt("bool", default="false"),
        },
    ),
    "decision_option": Table(
        columns={
            "node_id": ref("decision_node", "CASCADE"),
            "title": opt("text"),
            "action": opt("text"),
            "order_index": opt("int4"),
        },
    ),
    "decision_outcome": Table(
        columns={
            "option_id": ref("decision_option", "CASCADE"),
            "status": opt("decision_outcome_status"),
            "explanation": req("text"),
            "consequence": req("text"),
            "next_node_id": ref("decision_node", "NO ACTION", nullable=True),
            "score_delta": req("int4", default="0"),
            "citations": jsonb("CitationList", nullable=False),
        },
        unique=(("option_id",),),
    ),
    "role_play_session": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "scenario_id": ref("role_play_scenario", "RESTRICT", nullable=True),
            "current_node_id": ref("decision_node", "RESTRICT", nullable=True),
            "status": opt("role_play_session_status"),
            "session_score": req("int4", default="0"),
            "started_at": opt("timestamptz"),
            "completed_at": opt("timestamptz"),
        },
    ),
    "role_play_step": Table(
        columns={
            "session_id": ref("role_play_session", "CASCADE"),
            "node_id": ref("decision_node", "RESTRICT", nullable=True),
            "option_id": ref("decision_option", "RESTRICT", nullable=True),
            "status": opt("text"),  # A2 / C5
            "score_delta": opt("int4"),
            # History (migration 0009, ADR 0015)
            "explanation_snapshot": opt("text"),
            "consequence_snapshot": opt("text"),
            "citations_snapshot": jsonb("CitationList"),
            "rubric_version": opt("text"),
        },
        indexes={"ix_role_play_step_session_id_created_at": ("session_id", "created_at")},
    ),
    # ------------------------------------------------------------------ §10.7
    "quiz": Table(
        columns={
            "title": opt("text"),
            "topic": opt("text"),
            "difficulty": opt("text"),  # C4
            "source_id": ref("content_source", "RESTRICT", nullable=True),
            "status": opt("quiz_status"),
        },
    ),
    "question": Table(
        columns={
            "quiz_id": ref("quiz", "CASCADE"),
            "question_type": opt("question_type"),
            "prompt": opt("text"),
            "options": jsonb("QuestionOptions"),
            "correct_answer": jsonb("CorrectAnswer", nullable=False),
            "explanation": req("text"),
            "difficulty": opt("text"),  # C4
            "reference_type": opt("content_type"),
            "reference_id": opt("uuid"),
            "origin": opt("question_origin"),
            "verification_status": req("verification_status"),
            "reviewer_id": ref("user", "RESTRICT", nullable=True),
            "reviewed_at": opt("timestamptz"),
        },
    ),
    "quiz_attempt": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "quiz_id": ref("quiz", "RESTRICT", nullable=True),
            "score": opt("numeric(5,2)"),
            "total": opt("int4"),
            "correct": opt("int4"),
            "started_at": opt("timestamptz"),
            "submitted_at": opt("timestamptz"),
            "idempotency_key": req("text"),
            "quiz_version": opt("text"),  # v3.4 (0008)
        },
        unique=(("user_id", "idempotency_key"),),
        checks=("char_length(quiz_version) = 64",),
    ),
    "answer": Table(
        columns={
            "attempt_id": ref("quiz_attempt", "CASCADE"),
            "question_id": ref("question", "RESTRICT", nullable=True),
            "given_answer": jsonb("GivenAnswer"),  # v3.4: resolves C3 for gradable types
            "is_correct": opt("bool"),
            "correct_answer_snapshot": jsonb("CorrectAnswer"),  # v3.4 (0008)
            "explanation_snapshot": opt("text"),  # v3.4 (0008)
        },
    ),
}
