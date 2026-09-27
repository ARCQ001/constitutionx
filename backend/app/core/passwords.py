"""Password hashing — REQ-SEC-002; ADR 0011 (B9, D10), Stage 3 decision S3-D2.

Argon2id with the OWASP minimum profile: time cost 2, memory 19 MiB,
parallelism 1. Hashing runs in a worker thread (``asyncio.to_thread``), so it
never blocks the event loop, and at most ``HASH_CONCURRENCY`` hashes run at
once, which bounds both CPU and memory (4 × 19 MiB).

Why this profile. D10 approved the RFC 9106 low-memory profile (t=3, 64 MiB,
p=4) if a login stayed within the 300 ms budget. Measured in Stage 3 on the
development laptop (i5-1145G7, 8 logical CPUs), 8 simultaneous verifications
had a p95 of 616 ms at best under that profile, so D10's approved fallback was
chosen instead. Under this profile, with 4 concurrent hashes, the same
benchmark gave a p95 of 116 ms for 8 simultaneous verifications and 219 ms for
16. Those numbers describe that laptop only: production hardware is unknown,
they are not a production latency guarantee, and the login endpoint is
measured later (Stage 5, and Phase 23 on production hardware). Peak process
memory was not measured (the Windows measurement failed); the bound above is
arithmetic, not a reading.

A password is never logged, returned or placed in an exception.
"""

from __future__ import annotations

import asyncio
import logging
import secrets

from argon2 import PasswordHasher as Argon2Hasher
from argon2 import Type
from argon2.exceptions import VerificationError, VerifyMismatchError

TIME_COST = 2
MEMORY_COST_KIB = 19_456  # 19 MiB
PARALLELISM = 1
HASH_CONCURRENCY = 4

_log = logging.getLogger("app.passwords")


def _encodable(password: str) -> bool:
    """Argon2 hashes UTF-8 bytes; a lone surrogate has none."""
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class PasswordHasher:
    """Argon2id hashing and verification for one application."""

    def __init__(self) -> None:
        self._argon2 = Argon2Hasher(
            time_cost=TIME_COST,
            memory_cost=MEMORY_COST_KIB,
            parallelism=PARALLELISM,
            type=Type.ID,
        )
        self._gate = asyncio.Semaphore(HASH_CONCURRENCY)
        self._dummy_hash: str | None = None

    async def hash(self, password: str) -> str:
        """The Argon2id hash of ``password``, salted, in PHC string form."""
        if not _encodable(password):
            # Raised outside any except block: no cause or context holds it.
            raise ValueError("the password cannot be encoded as UTF-8")
        async with self._gate:
            return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, stored_hash: str, password: str) -> bool:
        """Whether ``password`` matches ``stored_hash``. Never raises for a bad hash.

        A malformed stored hash fails closed (S3-D6): the answer is ``False``,
        exactly as for a wrong password, and only an integrity-fault event is
        logged — never the hash or the password.
        """
        if not _encodable(password):
            return False  # it cannot match anything that was ever hashed
        async with self._gate:
            return await asyncio.to_thread(self._verify, stored_hash, password)

    def needs_rehash(self, stored_hash: str) -> bool:
        """Whether a hash that just verified was made with other parameters.

        Call it only after a successful :meth:`verify`, on the same hash.
        """
        return self._argon2.check_needs_rehash(stored_hash)

    async def verify_dummy(self, password: str) -> bool:
        """A real Argon2 verification that always fails, for an unknown account.

        Login spends the same work whether or not the email exists, so its
        timing does not reveal which (REQ-SEC-008). The dummy hash is made from
        a random password on first use, with the same parameters.
        """
        if self._dummy_hash is None:
            self._dummy_hash = await self.hash(secrets.token_urlsafe(32))
        await self.verify(self._dummy_hash, password)
        return False

    def _verify(self, stored_hash: str, password: str) -> bool:
        try:
            return self._argon2.verify(stored_hash, password)
        except VerifyMismatchError:
            return False
        except (VerificationError, ValueError) as exc:
            # Malformed, truncated or foreign hash: log the type only. The
            # formatter never renders an exception's message (REQ-OBS-003).
            _log.error("auth_integrity_fault", exc_info=exc)
            return False
