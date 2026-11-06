"""Which database the destructive test fixtures may touch (ADR 0010, A6; Phase 6 slice 8).

The database fixtures migrate their target down to ``base`` and up again, and some
tests commit and then delete content rows: the target is wiped. The foreign-table
guard in ``conftest.py`` refuses a database holding tables this schema does not own,
but a misconfigured URL naming the development database would pass it. This guard
runs first and refuses any target that is not provably the disposable test database.

It judges the target the driver will **actually** use. SQLAlchemy's asyncpg dialect
merges a URL's query parameters over its path, so ``…/constitutionx_v3_test?database=
constitutionx_dev`` would connect to ``constitutionx_dev``. The effective database,
host and port are therefore taken from ``PGDialect_asyncpg().create_connect_args`` —
the suite's own driver, computed offline — never from the path alone.

The same rule holds everywhere, locally and in CI; no environment marker is trusted:

- ``TEST_DATABASE_URL`` carries no query string, and its effective target is the
  database ``constitutionx_v3_test`` (the one ADR 0010 has each developer create) on a
  loopback host (``localhost``, or a loopback IP address), with one host and one port.
  No Unix-socket configuration is documented for the project, so a socket target —
  like a missing host, which asyncpg would resolve from its environment — is refused.
- ``DATABASE_URL`` is set, its effective target can be established, and its effective
  database is another one. CI's backend job sets a placeholder that is never
  connected, as the build job does.

Anything missing, unparseable or ambiguous (several hosts, a ``dsn``, a repeated
parameter) fails closed. Problems name the rule broken, never a URL, host, user,
password, port or database name taken from the configuration.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

TEST_DATABASE = "constitutionx_v3_test"
DEFAULT_PORT = 5432


@dataclass(frozen=True, slots=True)
class Target:
    """What the asyncpg driver would connect to."""

    database: str
    host: str
    port: int


def _parse(raw: str) -> URL | None:
    try:
        return make_url(raw)
    except (ArgumentError, ValueError):
        return None


def _effective(url: URL) -> Target | None:
    """The effective target, or ``None`` when it cannot be established unambiguously."""
    try:
        dialect = PGDialect_asyncpg()  # type: ignore[no-untyped-call]
        connect_args = dialect.create_connect_args(url)  # type: ignore[no-untyped-call]
    except (ArgumentError, ValueError, TypeError):
        return None
    kwargs: dict[str, object] = connect_args[1]
    database, host, port = (
        kwargs.get("database"),
        kwargs.get("host"),
        kwargs.get("port", DEFAULT_PORT),
    )
    if "dsn" in kwargs or not isinstance(database, str) or not database:
        return None
    if not isinstance(host, str) or not host:
        return None  # several hosts, or none (asyncpg would take it from its environment)
    if isinstance(port, bool) or not isinstance(port, int):
        return None
    return Target(database, host, port)


def is_loopback(host: str) -> bool:
    """``localhost``, or an IP address in the loopback range — never a name to resolve."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _test_problem(test_url: str | None) -> tuple[Target | None, str | None]:
    if not test_url:
        return None, "TEST_DATABASE_URL is not set"
    url = _parse(test_url)
    if url is None:
        return None, "TEST_DATABASE_URL cannot be parsed"
    if url.query:
        return None, "TEST_DATABASE_URL must not carry query parameters"
    target = _effective(url)
    if target is None:
        return None, "TEST_DATABASE_URL does not resolve to one database, host and port"
    if target.database != TEST_DATABASE:
        return None, f"TEST_DATABASE_URL must name the disposable test database {TEST_DATABASE}"
    if not is_loopback(target.host):
        return None, "TEST_DATABASE_URL must point at a loopback host"
    return target, None


def target_problems(test_url: str | None, app_url: str | None) -> list[str]:
    """Why the destructive fixtures must not run against ``test_url``; none if they may."""
    test, problem = _test_problem(test_url)
    if problem is not None or test is None:
        return [problem or "TEST_DATABASE_URL cannot be established"]
    if not app_url:
        return ["DATABASE_URL is not set, so the test target cannot be told apart"]
    url = _parse(app_url)
    app = None if url is None else _effective(url)
    if app is None:
        return ["DATABASE_URL does not resolve to one database, host and port"]
    if app.database == test.database:
        # The same database, or one that cannot be proved to be another.
        return ["TEST_DATABASE_URL can resolve to the application database"]
    return []
