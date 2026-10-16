"""Explicit database targets for the quiz commands; without a database.

Fixture URLs only (``example.invalid`` and loopback); none is ever connected to.
"""

from __future__ import annotations

import pytest

from scripts.quiz.target import TargetError, resolve_target

ENV = "CX_QUIZ_TOOL_FIXTURE_URL"
MARKER = "fixture-marker-value"
DEMO = f"postgresql+asyncpg://demo:{MARKER}@127.0.0.1:5432/constitutionx_demo"


def test_a_write_names_the_variable_and_the_expected_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV, DEMO)
    target = resolve_target(ENV, "constitutionx_demo", write=True)
    assert target.database == "constitutionx_demo"
    assert target.loopback
    described = target.describe()
    assert MARKER not in described and "demo:" not in described and "127.0.0.1" not in described


@pytest.mark.parametrize(
    ("value", "expect", "write", "reason"),
    [
        (None, None, False, "is not set"),
        ("postgresql://demo@127.0.0.1/x", None, False, "must be a postgresql+asyncpg URL"),
        ("postgresql+asyncpg://demo@127.0.0.1/x?host=elsewhere", None, False, "query"),
        ("postgresql+asyncpg://demo@127.0.0.1/", None, False, "names no database"),
        (DEMO, None, True, "needs --expect-database"),
        (DEMO, "another", True, "is not the database"),
        (
            "postgresql+asyncpg://demo@127.0.0.1/constitutionx_v3_test",
            "constitutionx_v3_test",
            True,
            "disposable test database",
        ),
    ],
)
def test_refusals_never_echo_the_url(
    monkeypatch: pytest.MonkeyPatch,
    value: str | None,
    expect: str | None,
    write: bool,
    reason: str,
) -> None:
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    with pytest.raises(TargetError) as caught:
        resolve_target(ENV, expect, write=write)
    assert reason in str(caught.value)
    assert MARKER not in str(caught.value) and "127.0.0.1" not in str(caught.value)


def test_a_dry_run_needs_no_expected_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV, DEMO.replace("127.0.0.1", "db.example.invalid"))
    target = resolve_target(ENV, None, write=False)
    assert not target.loopback
