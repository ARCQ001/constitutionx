"""The database-target guard — ADR 0010 (A6); Phase 6 slice 8.

Every URL here is synthetic and nothing connects: the guard only parses, and computes the
driver's connection arguments offline. It must judge the target the asyncpg driver would
actually use, accept only the disposable test database on a loopback host beside another
application database, refuse everything else — query overrides, remote, socket and
ambiguous hosts, repeated or multiple values — fail closed on missing configuration, and
never repeat a URL, host, user, password, port or database name from the configuration.
No environment marker (``CI``, ``GITHUB_ACTIONS``) changes any of this.
"""

from __future__ import annotations

import pytest

from tests.database.target_guard import is_loopback, target_problems

SCHEME = "postgresql+asyncpg://"
TEST = f"{SCHEME}dev:pw@localhost:5432/constitutionx_v3_test"
APP = f"{SCHEME}dev:pw@localhost:5432/constitutionx_dev"
CI_TEST = f"{SCHEME}constitutionx_ci@localhost:5432/constitutionx_v3_test"
CI_APP = f"{SCHEME}placeholder@127.0.0.1:9/unused"

NAME = "TEST_DATABASE_URL must name the disposable test database constitutionx_v3_test"
QUERY = "TEST_DATABASE_URL must not carry query parameters"
LOOPBACK = "TEST_DATABASE_URL must point at a loopback host"
UNRESOLVED = "TEST_DATABASE_URL does not resolve to one database, host and port"
SAME = "TEST_DATABASE_URL can resolve to the application database"
APP_UNRESOLVED = "DATABASE_URL does not resolve to one database, host and port"


# ------------------------------------------------------------------- accepted


@pytest.mark.parametrize(
    "test_url",
    [
        TEST,
        f"{SCHEME}dev:pw@localhost/constitutionx_v3_test",
        f"{SCHEME}dev:pw@LOCALHOST/constitutionx_v3_test",
        f"{SCHEME}dev:pw@127.0.0.1:5432/constitutionx_v3_test",
        f"{SCHEME}dev:pw@127.0.0.2/constitutionx_v3_test",
        f"{SCHEME}dev:pw@[::1]:5432/constitutionx_v3_test",
        f"{SCHEME}dev:p%40ss%3Aword@localhost/constitutionx_v3_test",
    ],
    ids=["localhost", "default port", "upper case", "127.0.0.1", "127.0.0.2", "::1", "encoded"],
)
def test_the_test_database_on_a_loopback_host_is_accepted(test_url: str) -> None:
    assert target_problems(test_url, APP) == []


def test_the_ci_backend_job_configuration_is_accepted() -> None:
    """The job's container URL beside its never-connected placeholder (ci.yml)."""
    assert target_problems(CI_TEST, CI_APP) == []


def test_environment_markers_change_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    legacy = f"{SCHEME}constitutionx_ci@localhost:5432/constitutionx_test"

    assert target_problems(legacy, None) == [NAME]
    assert target_problems(CI_TEST, None) == [
        "DATABASE_URL is not set, so the test target cannot be told apart"
    ]


# ------------------------------------------------------------------- the test target


@pytest.mark.parametrize(
    ("test_url", "problem"),
    [
        (None, "TEST_DATABASE_URL is not set"),
        ("", "TEST_DATABASE_URL is not set"),
        ("not a url", "TEST_DATABASE_URL cannot be parsed"),
        (f"{SCHEME}dev:pw@localhost:5432", UNRESOLVED),
        (f"{SCHEME}dev:pw@localhost/constitutionx_dev", NAME),
        (f"{SCHEME}dev:pw@localhost/constitutionx_test", NAME),
        (f"{SCHEME}dev:pw@localhost/Constitutionx_V3_Test", NAME),
        (f"{SCHEME}dev:pw@localhost/constitutionx%5Fv3%5Ftest", NAME),
    ],
    ids=["missing", "empty", "unparseable", "no database", "dev", "legacy", "case", "encoded"],
)
def test_a_test_target_that_is_not_the_disposable_database_is_refused(
    test_url: str | None, problem: str
) -> None:
    assert target_problems(test_url, APP) == [problem]


@pytest.mark.parametrize(
    "query",
    [
        "database=constitutionx_dev",
        "host=prod.example.test",
        "port=6543",
        "user=postgres",
        "host=a.example.test:5432&host=b.example.test:5432",
        "dsn=postgresql://elsewhere/db",
        "ssl=require",
    ],
    ids=["database", "host", "port", "user", "repeated host", "dsn", "harmless-looking"],
)
def test_any_query_string_on_the_test_url_is_refused(query: str) -> None:
    """The driver merges query parameters over the path: ``?database=`` would redirect it."""
    assert target_problems(f"{TEST}?{query}", APP) == [QUERY]


@pytest.mark.parametrize(
    "host",
    [
        "db.example.test",
        "10.0.0.5",
        "192.168.1.10",
        "0.0.0.0",  # noqa: S104 - refused, never bound
        "my-laptop",
        "localhost.example.test",
    ],
    ids=["remote name", "private ip", "lan ip", "unspecified", "bare name", "lookalike"],
)
def test_a_remote_or_unidentified_host_is_refused(host: str) -> None:
    assert target_problems(f"{SCHEME}dev:pw@{host}:5432/constitutionx_v3_test", APP) == [LOOPBACK]


@pytest.mark.parametrize(
    "test_url",
    [
        f"{SCHEME}dev:pw@/constitutionx_v3_test",
        f"{SCHEME}dev:pw@%2Fvar%2Frun%2Fpostgresql/constitutionx_v3_test",
    ],
    ids=["no host (environment default)", "socket path as host"],
)
def test_socket_or_environment_dependent_targets_are_refused(test_url: str) -> None:
    """No Unix-socket configuration is documented for the project: fail closed."""
    assert target_problems(test_url, APP) in ([UNRESOLVED], [LOOPBACK])


# ------------------------------------------------------------------- the app database


@pytest.mark.parametrize(
    ("app_url", "problem"),
    [
        (None, "DATABASE_URL is not set, so the test target cannot be told apart"),
        ("", "DATABASE_URL is not set, so the test target cannot be told apart"),
        ("not a url", APP_UNRESOLVED),
        (f"{SCHEME}dev:pw@localhost:5432", APP_UNRESOLVED),
        (f"{SCHEME}dev:pw@/constitutionx_dev", APP_UNRESOLVED),
        (f"{SCHEME}dev:pw@localhost/constitutionx_dev?dsn=postgresql://x/y", APP_UNRESOLVED),
        (
            f"{SCHEME}dev:pw@/constitutionx_dev?host=a.example.test:5432&host=b.example.test:5432",
            APP_UNRESOLVED,
        ),
        (f"{SCHEME}dev:pw@localhost/constitutionx_dev?database=a&database=b", APP_UNRESOLVED),
    ],
    ids=[
        "missing",
        "empty",
        "unparseable",
        "no database",
        "no host",
        "dsn",
        "multi-host",
        "repeated",
    ],
)
def test_app_configuration_that_cannot_be_established_fails_closed(
    app_url: str | None, problem: str
) -> None:
    assert target_problems(TEST, app_url) == [problem]


@pytest.mark.parametrize(
    "app_url",
    [
        TEST,
        f"{SCHEME}other:secret@db.example.test/constitutionx_v3_test",
        f"{SCHEME}dev:pw@localhost/constitutionx_dev?database=constitutionx_v3_test",
        f"{SCHEME}dev:pw@localhost/constitutionx_dev?database=constitutionx_v3_test&user=x",
    ],
    ids=["identical", "same name elsewhere", "query override", "query override and user"],
)
def test_an_app_url_that_can_resolve_to_the_test_database_is_refused(app_url: str) -> None:
    assert target_problems(TEST, app_url) == [SAME]


def test_an_app_url_judged_by_its_effective_database() -> None:
    """An app path naming the test database, overridden to another one, is another one."""
    redirected = f"{SCHEME}dev:pw@localhost/constitutionx_v3_test?database=constitutionx_dev"

    assert target_problems(TEST, redirected) == []
    assert target_problems(TEST, f"{APP}?ssl=require&host=db.example.test") == []


# ------------------------------------------------------------------- loopback identity


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        ("localhost", True),
        ("LocalHost", True),
        ("127.0.0.1", True),
        ("127.255.255.254", True),
        ("::1", True),
        ("[::1]", True),
        ("0.0.0.0", False),  # noqa: S104 - not loopback
        ("::", False),
        ("128.0.0.1", False),
        ("localhost.localdomain", False),
        ("/var/run/postgresql", False),
        ("", False),
    ],
)
def test_loopback_is_localhost_or_a_loopback_address_never_a_name_to_resolve(
    host: str, loopback: bool
) -> None:
    assert is_loopback(host) is loopback


# ------------------------------------------------------------------- nothing repeated


def test_no_problem_repeats_anything_from_the_configuration() -> None:
    marked = f"{SCHEME}markeduser:markedsecret@marked-host.example.test:6543/markeddb"
    cases = [
        (marked, APP),
        (f"{SCHEME}markeduser:markedsecret@marked-host.example.test/constitutionx_v3_test", APP),
        (f"{TEST}?database=markeddb", APP),
        (TEST, marked.replace("markeddb", "constitutionx_v3_test")),
        (TEST, "markedsecret garbage"),
    ]
    for test_url, app_url in cases:
        problems = target_problems(test_url, app_url)
        assert problems, (test_url, app_url)
        joined = " ".join(problems)
        for marker in ("markeduser", "markedsecret", "marked-host", "6543", "markeddb"):
            assert marker not in joined
