"""The database URL fixtures never expose the password — REQ-OBS-003, REQ-SEC-015.

``TEST_DATABASE_URL`` carries a password. A failing test's report prints the
test's arguments and the values in a failed assertion, so the fixtures hand the
URL out as a ``SecretStr`` and it is unwrapped only where a library needs the
raw string. These tests assert on types, or use synthetic credentials: none of
them can render the real URL, even when it fails.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import SecretStr

from tests.database.conftest import _TestDatabaseSettings, settings_for


def _synthetic() -> tuple[str, str]:
    """A made-up URL and its password, built at run time."""
    password = "".join(["synthetic", "-", "db", "-", "pw"])
    return f"postgresql+asyncpg://cx_user:{password}@127.0.0.1:1986/cx_db", password


def test_the_real_fixtures_hand_out_secrets(request: pytest.FixtureRequest) -> None:
    """Checked by type name only, so even a regression prints no URL."""
    kinds = [
        type(request.getfixturevalue(name)).__name__
        for name in ("test_database_url", "migrated_url")
    ]

    assert kinds == ["SecretStr", "SecretStr"]


def test_the_loader_masks_the_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    url, password = _synthetic()
    monkeypatch.setenv("TEST_DATABASE_URL", url)
    monkeypatch.chdir(tmp_path)  # no .env

    loaded = _TestDatabaseSettings().test_database_url

    assert isinstance(loaded, SecretStr)
    for rendered in (repr(loaded), str(loaded), f"{loaded}"):
        assert password not in rendered
    assert loaded.get_secret_value() == url  # the real value is still there to unwrap


def test_a_failed_assertion_does_not_render_the_password() -> None:
    """A SecretStr in a failed assertion renders masked.

    It is built before the ``assert``, as the fixtures' values are: pytest also
    renders the arguments of calls made inside a failing ``assert``, so wrapping
    a raw string there would print it.
    """
    url, password = _synthetic()
    secret = SecretStr(url)

    with pytest.raises(AssertionError) as excinfo:
        assert secret == SecretStr("something else")

    assert password not in str(excinfo.value)


def test_a_plain_string_would_have_rendered_it() -> None:
    """The control: the diagnostic path above is real, so that test means something."""
    url, password = _synthetic()

    with pytest.raises(AssertionError) as excinfo:
        assert url == "something else"

    assert password in str(excinfo.value)


def test_settings_receive_the_unwrapped_url() -> None:
    """``Settings.database_url`` is a plain str; ``settings_for`` unwraps only there."""
    url, _ = _synthetic()

    assert settings_for(SecretStr(url)).database_url == url
