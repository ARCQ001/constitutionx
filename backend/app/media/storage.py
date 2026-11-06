"""Media object storage — §21 (REQ-VID-002, REQ-VID-032, REQ-VID-035, REQ-VID-037).

One small interface for the worker: put a local file under an immutable, versioned key, read
one back to a local file, and list or delete a prefix (cleanup of a failed package). Keys look
like ``videos/{video_id}/{version}/…`` and are never overwritten: putting an existing key is an
error. FastAPI never reads bytes through this interface (REQ-VID-031); it only names keys and
signs CDN URLs.

:class:`LocalStorage` is the development stand-in for S3-compatible object storage: a
private directory, served only by ``scripts/local_media_server.py`` (the CDN stand-in) and only
with a valid signed token. A hosted S3-compatible adapter is not built yet (no storage account).
"""

from __future__ import annotations

import shutil
from pathlib import Path, PurePosixPath
from typing import Protocol

from app.core.config import Settings


class StorageError(Exception):
    """The key is invalid, already exists, or is missing."""


def check_key(key: str) -> str:
    path = PurePosixPath(key)
    if not key or path.is_absolute() or ".." in path.parts or "\\" in key or key.endswith("/"):
        raise StorageError("invalid storage key")
    return str(path)


class MediaStorage(Protocol):
    provider: str

    def put_file(self, key: str, source: Path) -> None: ...

    def get_file(self, key: str, target: Path) -> None: ...

    def exists(self, key: str) -> bool: ...

    def list_prefix(self, prefix: str) -> list[str]: ...

    def delete_prefix(self, prefix: str) -> int: ...


class LocalStorage:
    provider = "local"

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self._root / check_key(key)).resolve()
        if self._root not in path.parents:
            raise StorageError("invalid storage key")
        return path

    def put_file(self, key: str, source: Path) -> None:
        target = self._path(key)
        if target.exists():
            raise StorageError("storage keys are immutable")  # REQ-VID-037
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        shutil.copyfile(source, partial)
        partial.replace(target)

    def get_file(self, key: str, target: Path) -> None:
        source = self._path(key)
        if not source.is_file():
            raise StorageError("missing object")
        shutil.copyfile(source, target)

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def list_prefix(self, prefix: str) -> list[str]:
        base = self._path(prefix)
        if not base.is_dir():
            return []
        return sorted(p.relative_to(self._root).as_posix() for p in base.rglob("*") if p.is_file())

    def delete_prefix(self, prefix: str) -> int:
        base = self._path(prefix)
        if not base.is_dir():
            return 0
        count = sum(1 for p in base.rglob("*") if p.is_file())
        shutil.rmtree(base)
        return count


def build_storage(settings: Settings) -> MediaStorage | None:
    """The configured storage, or None when media is not configured."""
    if settings.media_storage_provider == "local" and settings.media_local_root:
        return LocalStorage(Path(settings.media_local_root))
    return None
