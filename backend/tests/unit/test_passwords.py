"""Argon2id password hashing — REQ-SEC-002, REQ-SEC-008, REQ-PERF-004, REQ-OBS-003;
ADR 0011 (B9, D10), Stage 3 decisions S3-D2 (profile) and S3-D6 (malformed hash).

Every password here is synthetic and made up at run time.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import threading
import time
from typing import Any

import pytest
from argon2 import PasswordHasher as Argon2Hasher
from argon2 import Type

from app.core.logging import JsonFormatter
from app.core.passwords import (
    HASH_CONCURRENCY,
    MEMORY_COST_KIB,
    PARALLELISM,
    TIME_COST,
    PasswordHasher,
)

APPROVED_PREFIX = "$argon2id$v=19$m=19456,t=2,p=1$"


def _password(length: int = 16) -> str:
    return secrets.token_urlsafe(length)


@pytest.fixture
def hasher() -> PasswordHasher:
    return PasswordHasher()


def _integrity_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Integrity-fault records, rendered exactly as the application logs them."""
    formatter = JsonFormatter()
    return [
        formatter.format(record)
        for record in caplog.records
        if record.name == "app.passwords" and record.getMessage() == "auth_integrity_fault"
    ]


# --------------------------------------------------------------- the profile


def test_the_approved_profile() -> None:
    """S3-D2: OWASP minimum (t=2, 19 MiB, p=1) behind a semaphore of 4."""
    assert (TIME_COST, MEMORY_COST_KIB, PARALLELISM, HASH_CONCURRENCY) == (2, 19_456, 1, 4)


async def test_the_hash_is_argon2id_with_the_approved_parameters(hasher: PasswordHasher) -> None:
    password = _password()

    stored = await hasher.hash(password)

    assert stored.startswith(APPROVED_PREFIX)
    assert password not in stored


async def test_each_hash_is_salted(hasher: PasswordHasher) -> None:
    password = _password()

    assert await hasher.hash(password) != await hasher.hash(password)


# ------------------------------------------------------------- verification


@pytest.mark.parametrize(
    "password",
    [_password(), "pässwörd-ключ-密码-🔐", "p" * 128, "x" * 12],
    ids=["ascii", "unicode", "128-characters", "12-characters"],
)
async def test_the_right_password_verifies(hasher: PasswordHasher, password: str) -> None:
    stored = await hasher.hash(password)

    assert await hasher.verify(stored, password) is True


async def test_a_wrong_password_does_not_verify_and_is_not_a_fault(
    hasher: PasswordHasher, caplog: pytest.LogCaptureFixture
) -> None:
    stored = await hasher.hash(_password())

    with caplog.at_level(logging.ERROR, logger="app.passwords"):
        assert await hasher.verify(stored, _password()) is False

    assert _integrity_lines(caplog) == []


async def test_a_case_or_single_character_change_does_not_verify(hasher: PasswordHasher) -> None:
    password = "Correct-Horse-" + _password(8)
    stored = await hasher.hash(password)

    assert await hasher.verify(stored, password.lower()) is False
    assert await hasher.verify(stored, password[:-1]) is False


# ------------------------------------------------------------------ rehash


async def test_a_current_hash_needs_no_rehash(hasher: PasswordHasher) -> None:
    assert hasher.needs_rehash(await hasher.hash(_password())) is False


@pytest.mark.parametrize(
    "older",
    [
        Argon2Hasher(),  # the RFC 9106 low-memory profile
        Argon2Hasher(time_cost=1, memory_cost=19_456, parallelism=1),
        Argon2Hasher(time_cost=2, memory_cost=19_456, parallelism=1, type=Type.I),
    ],
    ids=["rfc9106", "weaker-time-cost", "argon2i"],
)
async def test_a_hash_made_with_other_parameters_needs_rehash(
    hasher: PasswordHasher, older: Argon2Hasher
) -> None:
    password = _password()
    stored = older.hash(password)

    assert await hasher.verify(stored, password) is True
    assert hasher.needs_rehash(stored) is True


# ---------------------------------------------- malformed stored hash (S3-D6)


def _malformed() -> dict[str, str]:
    valid = Argon2Hasher(time_cost=2, memory_cost=19_456, parallelism=1).hash(_password())
    return {
        "empty": "",
        "not-a-hash": "not-a-hash-" + secrets.token_hex(8),
        "truncated": valid[:-10],
        "bcrypt": "$2b$12$" + secrets.token_hex(26) + "a",
        "non-ascii": "$argon2id$v=19$m=19456,t=2,p=1$ñ$ñ",
        "bad-parameters": "$argon2id$v=19$m=x,t=2,p=1$c2FsdHNhbHQ$aGFzaA",
    }


@pytest.mark.parametrize("kind", list(_malformed()))
async def test_a_malformed_hash_fails_closed_and_logs_only_the_fault(
    hasher: PasswordHasher, caplog: pytest.LogCaptureFixture, kind: str
) -> None:
    stored = _malformed()[kind]
    password = _password()

    with caplog.at_level(logging.ERROR, logger="app.passwords"):
        verified = await hasher.verify(stored, password)

    assert verified is False  # the same answer as a wrong password
    lines = _integrity_lines(caplog)
    assert len(lines) == 1
    assert '"event": "auth_integrity_fault"' in lines[0]
    assert '"exc_type": ' in lines[0]
    assert password not in lines[0]
    if stored:
        assert stored not in lines[0]


# ------------------------------------------------ dummy verification (timing)


async def test_a_dummy_verification_always_fails(hasher: PasswordHasher) -> None:
    assert await hasher.verify_dummy(_password()) is False


class _CountingArgon2:
    """Delegates every call to the hasher's real Argon2 and records it."""

    def __init__(self, real: Argon2Hasher) -> None:
        self.real = real
        self.verified: list[str] = []
        self.hashed = 0

    def hash(self, password: str) -> str:
        self.hashed += 1
        return self.real.hash(password)

    def verify(self, stored: str, password: str) -> bool:
        self.verified.append(stored)
        return self.real.verify(stored, password)


async def test_a_dummy_verification_does_real_argon2_work(
    hasher: PasswordHasher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One genuine Argon2id verification per call, against an approved-profile hash."""
    counting = _CountingArgon2(hasher._argon2)
    monkeypatch.setattr(hasher, "_argon2", counting)

    assert await hasher.verify_dummy(_password()) is False
    assert await hasher.verify_dummy(_password()) is False

    assert len(counting.verified) == 2
    assert all(stored.startswith(APPROVED_PREFIX) for stored in counting.verified)
    assert counting.hashed == 1  # the dummy hash is made once, on first use


# ------------------------------------------------ concurrency and the event loop


class _SlowArgon2:
    """Stands in for Argon2: each call holds a worker thread for ``seconds``."""

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self.active = 0
        self.peak = 0
        self.threads: set[int] = set()
        self._lock = threading.Lock()

    def _work(self) -> None:
        with self._lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.threads.add(threading.get_ident())
        time.sleep(self.seconds)
        with self._lock:
            self.active -= 1

    def hash(self, _password: str) -> str:
        self._work()
        return APPROVED_PREFIX + "c2FsdA$aGFzaA"

    def verify(self, _stored: str, _password: str) -> bool:
        self._work()
        return True


async def test_no_more_than_4_hashes_run_at_once(
    hasher: PasswordHasher, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = _SlowArgon2(seconds=0.05)
    monkeypatch.setattr(hasher, "_argon2", slow)

    await asyncio.gather(*(hasher.hash(_password()) for _ in range(8)))
    await asyncio.gather(*(hasher.verify("stored", _password()) for _ in range(8)))

    assert slow.peak == HASH_CONCURRENCY
    assert slow.threads != {threading.get_ident()}  # the work ran off the event loop


async def test_the_event_loop_keeps_running_while_hashing(
    hasher: PasswordHasher, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each hash holds its worker for 200 ms; the loop never stalls anywhere near that."""
    monkeypatch.setattr(hasher, "_argon2", _SlowArgon2(seconds=0.2))
    beats: list[float] = []
    done = asyncio.Event()

    async def heartbeat() -> None:
        while not done.is_set():
            beats.append(time.perf_counter())
            await asyncio.sleep(0.005)

    beating = asyncio.create_task(heartbeat())
    await asyncio.gather(*(hasher.hash(_password()) for _ in range(8)))
    done.set()
    await beating

    gaps = [later - earlier for earlier, later in zip(beats, beats[1:], strict=False)]
    assert len(beats) > 10
    assert max(gaps) < 0.1  # a blocked loop would stall for at least 0.2 s


async def test_real_hashing_leaves_the_loop_responsive(hasher: PasswordHasher) -> None:
    ticks = 0
    done = asyncio.Event()

    async def heartbeat() -> None:
        nonlocal ticks
        while not done.is_set():
            ticks += 1
            await asyncio.sleep(0)

    beating = asyncio.create_task(heartbeat())
    await asyncio.gather(*(hasher.hash(_password()) for _ in range(8)))
    done.set()
    await beating

    assert ticks > 8  # the loop ran other work while Argon2 was hashing


# ------------------------------------------------------ nothing is revealed


async def test_an_unencodable_password_is_refused_without_being_repeated(
    hasher: PasswordHasher, caplog: pytest.LogCaptureFixture
) -> None:
    """A lone surrogate has no UTF-8 form. The error names the problem, not the input."""
    password = "secret-" + secrets.token_hex(6) + "\ud800"

    with pytest.raises(ValueError, match="cannot be encoded") as excinfo:
        await hasher.hash(password)
    with caplog.at_level(logging.ERROR, logger="app.passwords"):
        assert await hasher.verify(APPROVED_PREFIX + "c2FsdA$aGFzaA", password) is False

    error: Any = excinfo.value
    rendered = " ".join([str(error), repr(error), repr(error.args)])
    assert password[:-1] not in rendered
    assert error.__cause__ is None
    assert error.__context__ is None
    assert _integrity_lines(caplog) == []  # not a stored-hash fault


async def test_a_password_never_reaches_the_hash_or_the_log(
    hasher: PasswordHasher, caplog: pytest.LogCaptureFixture
) -> None:
    password = _password()

    with caplog.at_level(logging.DEBUG):
        stored = await hasher.hash(password)
        await hasher.verify(stored, password)
        await hasher.verify(stored, _password())
        await hasher.verify("not-a-hash", password)
        await hasher.verify_dummy(password)

    formatter = JsonFormatter()
    rendered = "\n".join(formatter.format(record) for record in caplog.records)
    assert password not in stored
    assert password not in rendered
    assert all(password not in record.getMessage() for record in caplog.records)
