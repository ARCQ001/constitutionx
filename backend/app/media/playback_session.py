"""Server-signed playback sessions — ordering for video progress (proposed migration 0012).

``POST /videos/{id}/playback`` issues a token naming the user, the video, a random session id
and the **server** time the session started (microseconds). Each progress report carries the
token and a sequence number the app increments within that session. The server verifies the
signature and orders reports by ``(issued_at, seq)``: nothing about the order comes from the
client's clock. Tokens live 24 hours; a report on an older token is refused and the app asks
for a new playback session.

The MAC is built in ``app/media/signing.py`` (the sanctioned HMAC module for media) with a key
derived from ``JWT_SECRET`` for this purpose only; the token carries no secret.
"""

from __future__ import annotations

import base64
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.media.signing import playback_session_mac

LIFETIME = timedelta(hours=24)


class InvalidSession(Exception):
    """Malformed, forged, for another user or video, or expired."""


@dataclass(frozen=True)
class PlaybackSession:
    user_id: uuid.UUID
    video_id: uuid.UUID
    session_id: str
    issued_at: datetime


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue(secret: str, user_id: uuid.UUID, video_id: uuid.UUID, now: datetime) -> str:
    body = json.dumps(
        {
            "u": str(user_id),
            "v": str(video_id),
            "s": secrets.token_hex(8),
            "t": int(now.timestamp() * 1_000_000),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    mac = playback_session_mac(secret, body)
    return f"{_b64(body)}.{_b64(mac)}"


def verify(
    secret: str, token: str, user_id: uuid.UUID, video_id: uuid.UUID, now: datetime
) -> PlaybackSession:
    try:
        body_text, mac_text = token.split(".", 1)
        body, mac = _unb64(body_text), _unb64(mac_text)
    except (ValueError, TypeError):
        raise InvalidSession("malformed") from None
    if not hmac.compare_digest(mac, playback_session_mac(secret, body)):
        raise InvalidSession("signature")
    try:
        data = json.loads(body)
        session = PlaybackSession(
            uuid.UUID(data["u"]),
            uuid.UUID(data["v"]),
            str(data["s"]),
            datetime.fromtimestamp(int(data["t"]) / 1_000_000, UTC),
        )
    except (ValueError, KeyError, TypeError):
        raise InvalidSession("malformed") from None
    if session.user_id != user_id or session.video_id != video_id:
        raise InvalidSession("another user or video")
    if session.issued_at > now + timedelta(seconds=5) or now - session.issued_at > LIFETIME:
        raise InvalidSession("expired")
    return session
