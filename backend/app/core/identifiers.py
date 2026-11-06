"""Keyed identifier hashing — REQ-OBS-003 (spec v3.2), ADR 0011 (B11, K4).

``HMAC-SHA-256(IDENTIFIER_HASH_SECRET, purpose ‖ 0x00 ‖ value)`` as 64
lower-case hexadecimal characters. The purpose label keeps the digests of
different kinds of value apart, so a user id and a user agent that happen to
share text never share a digest. The same secret, purpose and value always
give the same digest; the value itself never appears in it.

Rotating ``IDENTIFIER_HASH_SECRET`` changes every digest: log correlation
breaks across the rotation point and stored ``user_agent_hash`` values can no
longer be compared with new ones.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from enum import StrEnum

from app.core.config import Settings


class HashPurpose(StrEnum):
    USER_ID = "user_id"
    USER_AGENT = "user_agent"
    # Rate-limit subjects (ADR 0011, Rate limiting): one label per group.
    RL_LOGIN = "rl:login"
    RL_REGISTER = "rl:register"
    RL_REFRESH = "rl:refresh"
    RL_CONTENT_READ = "rl:content_read"  # Phase 5 (ADR 0012)
    RL_PROGRESS_WRITE = "rl:progress_write"  # Phase 6 (ADR 0014)
    RL_QUIZ_ATTEMPT = "rl:quiz_attempt"  # Phase 6 (ADR 0014)
    RL_ROLE_PLAY_DECISION = "rl:role_play_decision"  # ADR 0015
    RL_AI_TEACHER = "rl:ai_teacher"  # ADR 0016 (§9.6)
    RL_AI_DOCUMENT = "rl:ai_document"  # ADR 0016 (§9.6 v3.5)
    RL_SCENARIO = "rl:scenario"  # §9.6 "Scenario Engine 15/hour"


class IdentifierHasher:
    """Pseudonymises identifiers with the application's identifier-hash secret."""

    def __init__(self, settings: Settings) -> None:
        self._key = settings.identifier_hash_secret

    def digest(self, purpose: HashPurpose, value: str) -> str:
        # surrogatepass: every str has one deterministic byte form.
        message = purpose.value.encode() + b"\x00" + value.encode("utf-8", "surrogatepass")
        key = self._key.get_secret_value().encode("utf-8")
        return hmac.new(key, message, hashlib.sha256).hexdigest()

    def user_id(self, user_id: uuid.UUID) -> str:
        """``user_id_hash`` (REQ-OBS-002) for the canonical form of the UUID."""
        return self.digest(HashPurpose.USER_ID, str(user_id))

    def user_agent(self, value: str | None) -> str | None:
        """``refresh_token.user_agent_hash``; ``None`` when there is no User-Agent."""
        return self.digest(HashPurpose.USER_AGENT, value) if value else None
