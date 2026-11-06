"""§10.1 (identity, progress, gamification) and §10.2 (content, provenance, review)."""

from __future__ import annotations

from tests.schema_spec.spec import Table, governance, jsonb, opt, ref, req

TABLES: dict[str, Table] = {
    # ------------------------------------------------------------------ §10.1
    "user": Table(
        columns={
            "email": req("citext"),
            "password_hash": req("text"),
            "display_name": opt("text"),
            "timezone_offset_minutes": opt("int4", default="0"),
            "status": opt("user_status", default="'active'::user_status"),
            "deletion_requested_at": opt("timestamptz"),
            "purge_after": opt("timestamptz"),
            "last_login_at": opt("timestamptz"),
        },
        unique=(("email",),),
    ),
    "refresh_token": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "jti": req("uuid"),
            "issued_at": opt("timestamptz"),
            "expires_at": opt("timestamptz"),
            "revoked_at": opt("timestamptz"),
            "replaced_by": opt("uuid"),
            "user_agent_hash": opt("text"),
        },
        unique=(("jti",),),
        indexes={"ix_refresh_token_user_id_expires_at": ("user_id", "expires_at")},
    ),
    "device_token": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "token": req("text"),
            "platform": opt("device_platform"),
            "last_seen_at": opt("timestamptz"),
        },
        unique=(("token",),),
    ),
    "user_progress": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "xp_total": req("int4", default="0"),
            "level": req("int4", default="1"),
            "streak_days": req("int4", default="0"),
            "last_activity_date": opt("date"),
        },
        unique=(("user_id",),),
        checks=("xp_total >= 0",),
    ),
    "xp_event": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "event_type": opt("text"),
            "activity_id": opt("text"),
            "xp_amount": opt("int4"),
            "idempotency_key": req("text"),
        },
        unique=(("user_id", "idempotency_key"),),
        checks=("xp_amount > 0",),
        indexes={"ix_xp_event_user_id_created_at": ("user_id", "created_at DESC")},
    ),
    # §9.5 / §10.1, spec v3.4 (migration 0008, ADR 0014)
    "request_idempotency": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "endpoint": req("idempotency_endpoint"),
            "idempotency_key": req("text"),
            "payload_fingerprint": req("text"),
            "content_type": req("content_type"),
            "content_id": req("uuid"),
            "quiz_attempt_id": ref("quiz_attempt", "CASCADE", nullable=True),
            "role_play_step_id": ref("role_play_step", "CASCADE", nullable=True),  # 0009
            "progress_status": opt("progress_status"),
            "completed_at": opt("timestamptz"),
            "xp_awarded": req("int4"),
            "xp_total": req("int4"),
            "streak_days": req("int4"),
        },
        unique=(("user_id", "endpoint", "idempotency_key"),),
        checks=(
            "char_length(idempotency_key) >= 8",
            "char_length(idempotency_key) <= 128",
            "char_length(payload_fingerprint) = 64",
            "xp_awarded >= 0",
            "xp_total >= 0",
            "streak_days >= 0",
        ),
    ),
    "progress_item": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "content_type": req("content_type"),
            "content_id": req("uuid"),
            "status": opt("progress_status"),
            "score": opt("numeric(5,2)"),
            "completed_at": opt("timestamptz"),
        },
        unique=(("user_id", "content_type", "content_id"),),
    ),
    "achievement": Table(
        columns={
            "code": req("text"),
            "title": opt("text"),
            "description": opt("text"),
            "criteria": jsonb("AchievementCriteria"),
            "xp_reward": opt("int4"),
        },
        unique=(("code",),),
    ),
    "user_achievement": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "achievement_id": ref("achievement", "RESTRICT"),
            "unlocked_at": opt("timestamptz"),
        },
        unique=(("user_id", "achievement_id"),),
    ),
    "bookmark": Table(
        columns={
            "user_id": ref("user", "CASCADE"),
            "content_type": req("content_type"),
            "content_id": req("uuid"),
        },
        unique=(("user_id", "content_type", "content_id"),),
    ),
    # ------------------------------------------------------------------ §10.2
    "content_source": Table(
        columns={
            "authority": req("text"),  # A5
            "document": req("text"),
            "source_type": opt("source_type"),
            "version": req("text"),
            "effective_date": opt("date"),  # A5 / C12
            "retrieved_at": opt("timestamptz"),
            "checksum": opt("text"),
            "licence_note": req("text"),
            "supersedes_id": ref("content_source", "RESTRICT", nullable=True),
            "superseded_by_id": ref("content_source", "RESTRICT", nullable=True),
        },
        unique=(("document", "version"),),
    ),
    "content_review": Table(
        columns={
            "content_type": req("content_type"),
            "content_id": req("uuid"),
            "reviewer_id": ref("user", "RESTRICT"),
            "action": opt("review_action"),
            "notes": opt("text"),
        },
        indexes={
            "ix_content_review_content_type_content_id_created_at": (
                "content_type",
                "content_id",
                "created_at DESC",
            )
        },
    ),
    "article": Table(
        columns={
            "number": req("text"),
            "part": opt("text"),
            "chapter": opt("text"),
            "title": opt("text"),
            "official_text": opt("text"),
            "simplified_explanation": opt("text"),
            "key_points": jsonb("KeyPoints"),
            **governance(),
            "supersedes_id": opt("uuid"),  # plain UUID, no FK (P3-D10)
            "superseded_by_id": opt("uuid"),
        },
        unique=(("number", "source_id"),),
        indexes={"ix_article_part": ("part",), "ix_article_number": ("number",)},
    ),
    "case": Table(
        columns={
            "name": opt("text"),
            "year": opt("int4"),
            "issue": opt("text"),
            "facts_summary": opt("text"),
            "judgment_summary": opt("text"),
            "significance": opt("text"),
            **governance(),
        },
    ),
    "institution": Table(
        columns={
            "name": opt("text"),
            "purpose": opt("text"),
            "constitutional_basis": opt("text"),
            "powers": jsonb("PowerList"),
            "functions": jsonb("FunctionList"),
            "limitations": jsonb("LimitationList"),
            **governance(),
        },
    ),
    "concept": Table(
        columns={"name": opt("text"), "description": opt("text"), **governance()},
    ),
    "learning_module": Table(
        columns={
            "title": opt("text"),
            "objective": opt("text"),
            "body": opt("text"),
            "topic": opt("text"),
            "order_index": opt("int4"),
            **governance(),
        },
    ),
    "content_relation": Table(
        columns={
            "from_type": req("content_type"),
            "from_id": req("uuid"),
            "to_type": req("content_type"),
            "to_id": req("uuid"),
            "relation_type": req("relation_type"),
        },
        unique=(("from_type", "from_id", "to_type", "to_id", "relation_type"),),
        indexes={"ix_content_relation_from_type_from_id": ("from_type", "from_id")},
    ),
}
