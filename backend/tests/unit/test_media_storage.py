"""Local media storage and its development-only guard — §21 (REQ-VID-032, REQ-VID-037)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import ConfigurationError, Settings
from app.media.storage import LocalStorage, StorageError
from tests.unit.test_config import _base_kwargs


def test_keys_are_immutable_and_confined_to_the_root(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "media")
    source = tmp_path / "a.ts"
    source.write_bytes(b"segment")
    storage.put_file("videos/v/1/a.ts", source)
    assert storage.exists("videos/v/1/a.ts")
    with pytest.raises(StorageError):
        storage.put_file("videos/v/1/a.ts", source)  # never overwritten (REQ-VID-037)
    for bad in ("../escape.ts", "/abs.ts", "videos/../../x.ts", r"videos\x.ts", ""):
        with pytest.raises(StorageError):
            storage.put_file(bad, source)
    assert storage.list_prefix("videos/v/1") == ["videos/v/1/a.ts"]
    assert storage.delete_prefix("videos/v") == 1
    assert storage.list_prefix("videos/v") == []


@pytest.mark.parametrize(
    "extra",
    [
        {"media_storage_provider": "local", "media_local_root": "x"},
        {"media_dev_fixtures_enabled": True},
    ],
)
def test_local_media_and_fixtures_are_refused_outside_development(extra: dict[str, object]) -> None:
    with pytest.raises((ValidationError, ConfigurationError, ValueError)):
        Settings(**{**_base_kwargs(), "app_env": "staging", **extra})  # type: ignore[arg-type]
    Settings(**{**_base_kwargs(), "app_env": "development", **extra})  # type: ignore[arg-type]
