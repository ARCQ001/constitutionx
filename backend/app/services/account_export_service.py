"""Account data export — ``GET /auth/me/export`` (REQ-ACC-008; spec v3.5, C9).

Returns the caller's own data as JSON: profile, progress totals and items, XP ledger,
achievements earned, bookmarks, quiz attempts with their answers, role-play sessions with
their steps, scenario sessions, watch progress and — v3.5 C9 — AI Teacher threads with their
messages and document metadata (``app/services/ai_account_data.py``). Rate-limited to one
export per rolling 24 hours.

Not included, by REQ-ACC-008: other users' data; content bodies (Article, rule or video
text); credentials and session machinery (password hash, refresh and device tokens,
idempotency records). The user's own retained extracted PDF text **is** included, with page
references and OCR-derived text marked (owner decision 2026-10-19).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.redis import RedisClient
from app.services.ai_account_data import export_ai_data

WINDOW_SECONDS = 86_400

# Each query returns one JSON value per row; the caller's own id is never repeated.
_ROWS: dict[str, str] = {
    "progress_items": (
        "select to_jsonb(t) - 'user_id' from progress_item t where t.user_id = :u "
        "order by t.created_at"
    ),
    "xp_events": (
        "select to_jsonb(t) - 'user_id' from xp_event t where t.user_id = :u order by t.created_at"
    ),
    "achievements": (
        "select to_jsonb(t) - 'user_id' from user_achievement t where t.user_id = :u "
        "order by t.created_at"
    ),
    "bookmarks": (
        "select to_jsonb(t) - 'user_id' from bookmark t where t.user_id = :u order by t.created_at"
    ),
    "quiz_attempts": (
        "select (to_jsonb(a) - 'user_id') || jsonb_build_object('answers', coalesce(("
        "select jsonb_agg(to_jsonb(x) - 'attempt_id' order by x.created_at) "
        "from answer x where x.attempt_id = a.id), '[]'::jsonb)) "
        "from quiz_attempt a where a.user_id = :u order by a.created_at"
    ),
    "role_play_sessions": (
        "select (to_jsonb(s) - 'user_id') || jsonb_build_object('steps', coalesce(("
        "select jsonb_agg(to_jsonb(x) - 'session_id' order by x.created_at) "
        "from role_play_step x where x.session_id = s.id), '[]'::jsonb)) "
        "from role_play_session s where s.user_id = :u order by s.started_at"
    ),
    "scenario_sessions": (
        "select to_jsonb(t) - 'user_id' from scenario_session t where t.user_id = :u "
        "order by t.created_at"
    ),
    "video_progress": (
        "select to_jsonb(t) - 'user_id' from video_progress t where t.user_id = :u "
        "order by t.created_at"
    ),
}


def _key(user_id: uuid.UUID) -> str:
    return f"cx:export:{user_id}"


async def export_account(
    session: AsyncSession, redis: RedisClient, user_id: uuid.UUID
) -> dict[str, Any]:
    async def recent(r: Redis) -> int:
        return int(await r.ttl(_key(user_id)))

    remaining = await redis.run(recent)
    if remaining > 0:
        raise AppError(ErrorCode.RATE_LIMITED, headers={"Retry-After": str(remaining)})
    profile = (
        (
            await session.execute(
                text(
                    "select email::text as email, display_name, timezone_offset_minutes, "
                    "status::text as status, created_at, last_login_at, deletion_requested_at, "
                    'purge_after from "user" where id = :u'
                ),
                {"u": user_id},
            )
        )
        .mappings()
        .one()
    )
    totals = await session.scalar(
        text("select to_jsonb(t) - 'user_id' - 'id' from user_progress t where t.user_id = :u"),
        {"u": user_id},
    )
    data: dict[str, Any] = {
        "exported_at": datetime.now(UTC).isoformat(),
        "profile": {
            k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in profile.items()
        },
        "progress": totals,
    }
    for name, query in _ROWS.items():
        data[name] = list((await session.execute(text(query), {"u": user_id})).scalars())
    data["ai_teacher"] = await export_ai_data(session, user_id)

    async def mark(r: Redis) -> None:
        await r.set(_key(user_id), "1", ex=WINDOW_SECONDS)

    await redis.run(mark)
    return data
