"""Keyed identifier hashing — REQ-OBS-003 (spec v3.2), ADR 0011 (B11, K4).

The known answers were computed independently with the standard library's hmac
from a synthetic key; no real secret appears here.
"""

from __future__ import annotations

import re
import secrets
import uuid

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.identifiers import HashPurpose, IdentifierHasher

KAT_KEY = "constitutionx-identifier-kat-key-0123456789"
KAT_USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
KAT_USER_ID_DIGEST = "7e2f646009858a283bed693581da6d794a6b354863a71f96b5a7971dfeca953f"
KAT_USER_AGENT = "ConstitutionX/1.0 (Android 14)"
KAT_USER_AGENT_DIGEST = "4929e811f555044959884210d143dd54c0536aab2b20d4adb51bb55b91fd54a9"
HEX_64 = re.compile(r"[0-9a-f]{64}")


def _hasher(settings: Settings, key: str) -> IdentifierHasher:
    return IdentifierHasher(settings.model_copy(update={"identifier_hash_secret": SecretStr(key)}))


def test_known_answers(settings: Settings) -> None:
    """HMAC-SHA-256(key, purpose || 0x00 || value), computed independently."""
    hasher = _hasher(settings, KAT_KEY)

    assert hasher.user_id(KAT_USER_ID) == KAT_USER_ID_DIGEST
    assert hasher.user_agent(KAT_USER_AGENT) == KAT_USER_AGENT_DIGEST


def test_a_digest_is_64_lower_case_hex_characters(settings: Settings) -> None:
    digest = IdentifierHasher(settings).user_id(uuid.uuid4())

    assert HEX_64.fullmatch(digest)


def test_the_same_secret_purpose_and_value_give_the_same_digest(settings: Settings) -> None:
    user_id = uuid.uuid4()

    assert IdentifierHasher(settings).user_id(user_id) == IdentifierHasher(settings).user_id(
        user_id
    )


def test_a_different_secret_gives_a_different_digest(settings: Settings) -> None:
    user_id = uuid.uuid4()
    first = _hasher(settings, secrets.token_urlsafe(48))
    second = _hasher(settings, secrets.token_urlsafe(48))

    assert first.user_id(user_id) != second.user_id(user_id)


def test_purposes_are_kept_apart(settings: Settings) -> None:
    """The same text hashed for two purposes never shares a digest."""
    hasher = IdentifierHasher(settings)
    text = str(uuid.uuid4())

    assert hasher.digest(HashPurpose.USER_ID, text) != hasher.digest(HashPurpose.USER_AGENT, text)
    assert hasher.user_id(uuid.UUID(text)) == hasher.digest(HashPurpose.USER_ID, text)


# Rate-limit subjects (ADR 0011): purpose ‖ 0x00 ‖ value, the login value itself
# being ip ‖ 0x00 ‖ casefolded email. Computed independently from KAT_KEY.
_RATE_LIMIT_KATS = {
    HashPurpose.RL_LOGIN: (
        "203.0.113.9\x00reader@example.org",
        "aa9358b2970bd3bb1e40b8cc01314db1245ec5bf520f86da4393e04abb32d0f0",
    ),
    HashPurpose.RL_REGISTER: (
        "203.0.113.9",
        "143860325dfcad95936e967b818d872f56bb0d42301855b9b93b33a4b2ef51de",
    ),
    HashPurpose.RL_REFRESH: (
        str(KAT_USER_ID),
        "dc16763812d8988d528e876ce69b69dc4febdddf553e21675a9507cbd51d7fd4",
    ),
    HashPurpose.RL_CONTENT_READ: (
        str(KAT_USER_ID),
        "cca6adc2e827f3057a4f662ee16cb4560af109f26a1aba19e3bfd6c0bf01769f",
    ),
    HashPurpose.RL_PROGRESS_WRITE: (
        str(KAT_USER_ID),
        "cba43556c6321e71ad46040276899a88d349a61c7a7467c397cd434f15758371",
    ),
    HashPurpose.RL_QUIZ_ATTEMPT: (
        str(KAT_USER_ID),
        "0edba20c8a59a14ec3f41a0d7b6714819ccb5680f1d1ba13b1bb035a3d31a3b3",
    ),
}


@pytest.mark.parametrize(
    ("purpose", "value", "expected"),
    [(purpose, *answer) for purpose, answer in _RATE_LIMIT_KATS.items()],
    ids=[purpose.value for purpose in _RATE_LIMIT_KATS],
)
def test_rate_limit_known_answers(
    settings: Settings, purpose: HashPurpose, value: str, expected: str
) -> None:
    assert _hasher(settings, KAT_KEY).digest(purpose, value) == expected


def test_the_purpose_labels_are_exactly_the_approved_ones() -> None:
    assert {purpose.value for purpose in HashPurpose} == {
        "user_id",
        "user_agent",
        "rl:login",
        "rl:register",
        "rl:refresh",
        "rl:content_read",
        "rl:progress_write",
        "rl:quiz_attempt",
        "rl:role_play_decision",  # ADR 0015, §9.6
        "rl:ai_teacher",  # ADR 0016, §9.6
        "rl:ai_document",  # ADR 0016, §9.6 v3.5
        "rl:scenario",  # §9.6 Scenario Engine
    }


def test_every_purpose_gives_its_own_digest(settings: Settings) -> None:
    hasher = IdentifierHasher(settings)

    digests = {hasher.digest(purpose, "203.0.113.9") for purpose in HashPurpose}

    assert len(digests) == len(HashPurpose)


@pytest.mark.parametrize("value", [None, ""], ids=["missing", "empty"])
def test_no_user_agent_gives_none(settings: Settings, value: str | None) -> None:
    assert IdentifierHasher(settings).user_agent(value) is None


@pytest.mark.parametrize(
    "value",
    ["Mozilla/5.0 (Linux; Android 14)", "ConstitutionX/1.0 ñ ü 🔐", "x" * 4096, "odd \ud800 text"],
    ids=["browser", "unicode", "long", "lone-surrogate"],
)
def test_the_value_never_appears_in_the_digest(settings: Settings, value: str) -> None:
    digest = IdentifierHasher(settings).user_agent(value)

    assert digest is not None
    assert HEX_64.fullmatch(digest)
    assert value not in digest
    assert digest == IdentifierHasher(settings).user_agent(value)  # deterministic


def test_the_user_id_never_appears_in_its_digest(settings: Settings) -> None:
    user_id = uuid.uuid4()

    digest = IdentifierHasher(settings).user_id(user_id)

    assert str(user_id) not in digest
    assert user_id.hex not in digest


def test_the_secret_is_never_shown(settings: Settings) -> None:
    key = secrets.token_urlsafe(48)
    hasher = _hasher(settings, key)

    assert key not in repr(hasher)
    assert key not in hasher.user_id(uuid.uuid4())
