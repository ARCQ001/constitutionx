"""Which database a quiz command may touch — chosen explicitly, described without secrets.

The quiz commands never fall back to ``DATABASE_URL``. The operator names the environment
variable that holds the URL (``--database-url-env``), and a run that writes must also name
the database it expects (``--expect-database``), which must be the URL's effective
database. The disposable test database (``constitutionx_v3_test``) is refused for writes:
its fixtures empty tables, and passing the test suite's guard is not an authorization to
put demo content anywhere.

Diagnostics name the variable, the database and whether the host is loopback; never the
URL, user, password or host name.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

TEST_DATABASE = "constitutionx_v3_test"
_DRIVER = "postgresql+asyncpg"


class TargetError(Exception):
    """The database target is missing, unclear or not allowed; nothing is touched."""


@dataclass(frozen=True, slots=True)
class Target:
    url: str
    database: str
    loopback: bool
    env_name: str

    def describe(self) -> str:
        where = "a loopback host" if self.loopback else "a non-loopback host"
        return f"target: database {self.database} on {where} (from {self.env_name})"


def _loopback(host: str | None) -> bool:
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def resolve_target(env_name: str, expect_database: str | None, *, write: bool) -> Target:
    """The URL in ``env_name``, checked; ``TargetError`` says why not, without the URL."""
    raw = os.environ.get(env_name)
    if not raw:
        raise TargetError(f"{env_name} is not set")
    try:
        url = make_url(raw)
    except ArgumentError:
        raise TargetError(f"{env_name} is not a database URL") from None
    if url.drivername != _DRIVER:
        raise TargetError(f"{env_name} must be a {_DRIVER} URL")
    if url.query:
        raise TargetError(f"{env_name} must not carry query parameters")
    if not url.database:
        raise TargetError(f"{env_name} names no database")
    target = Target(raw, url.database, _loopback(url.host), env_name)
    if write:
        if expect_database is None:
            raise TargetError("a write run needs --expect-database naming the target database")
        if expect_database != url.database:
            raise TargetError(
                f"--expect-database {expect_database} is not the database {env_name} names"
            )
        if url.database == TEST_DATABASE:
            raise TargetError(f"{TEST_DATABASE} is the disposable test database; not for content")
    return target
