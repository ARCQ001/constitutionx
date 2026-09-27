"""The Redis test-database guard — ADR 0011, D16.

The decisions are pure, so they are tested here without touching any Redis
database the suite does not own. Passwords are built at run time.
"""

from __future__ import annotations

import secrets

import pytest

from tests.conftest import redis_endpoint, redis_ownership


def test_endpoint_is_host_port_and_database() -> None:
    password = secrets.token_hex(8)

    assert redis_endpoint(f"redis://:{password}@127.0.0.1:6379/15") == ("127.0.0.1", 6379, 15)


def test_endpoint_defaults_the_port_and_reports_an_unnamed_database() -> None:
    assert redis_endpoint("redis://localhost") == ("localhost", 6379, None)
    assert redis_endpoint("redis://localhost/") == ("localhost", 6379, None)


def test_the_application_database_is_recognised_whatever_the_password() -> None:
    """Credentials differ, the endpoint is the same: the suite must refuse it."""
    app = f"redis://:{secrets.token_hex(8)}@127.0.0.1:6379/0"
    test = f"redis://:{secrets.token_hex(8)}@127.0.0.1:6379/0"
    other_database = f"redis://:{secrets.token_hex(8)}@127.0.0.1:6379/15"

    assert redis_endpoint(app) == redis_endpoint(test)
    assert redis_endpoint(app) != redis_endpoint(other_database)


@pytest.mark.parametrize(
    ("key_count", "marked", "verdict"),
    [
        (0, False, "claim"),  # empty: the suite may claim it
        (0, True, "owned"),
        (7, True, "owned"),  # the suite's own keys
        (1, False, "refuse"),  # someone else's data: never emptied
        (500, False, "refuse"),
    ],
)
def test_ownership_verdict(key_count: int, marked: bool, verdict: str) -> None:
    assert redis_ownership(key_count, marked) == verdict
