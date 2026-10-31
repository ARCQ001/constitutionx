"""Fixtures for the video flow — §20.1, §21.

The app, guarded test database, Redis database 15 and the signed-in ``reader`` come from the
Articles fixtures (behind the existing target guard). Media storage is a temporary local
directory; the CDN stand-in's token check is called directly. Every video and source row is
removed when a test ends.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete

from app.core.config import Settings
from app.db.models.content import ContentSource
from app.db.models.video import Video
from app.media.storage import LocalStorage
from tests.articles.conftest import (
    app_for,
    auth_database_url,
    client_for,
    database,
    reader,
    test_database_url,
)
from tests.auth.conftest import AppFactory, ClientFactory, auth_settings, execute

__all__ = [
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client_for",
    "database",
    "reader",
    "test_database_url",
]

SIGNING_KEY = "test-signing-key-not-a-secret"


@pytest.fixture
def media_root(tmp_path: Path) -> Path:
    return tmp_path / "media"


@pytest.fixture
def video_settings(auth_settings: Settings, media_root: Path) -> Settings:
    return auth_settings.model_copy(
        update={
            "media_storage_provider": "local",
            "media_local_root": str(media_root),
            "media_cdn_base_url": "http://127.0.0.1:8002",
            "media_signing_key": SecretStr(SIGNING_KEY),
            "media_signed_url_ttl_seconds": 600,
            "media_dev_fixtures_enabled": True,
        }
    )


@pytest.fixture
def storage(media_root: Path) -> LocalStorage:
    return LocalStorage(media_root)


@pytest.fixture
def app(app_for: AppFactory, video_settings: Settings) -> FastAPI:
    return app_for(video_settings)


@pytest.fixture
def client(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(app)


@pytest.fixture
async def clean(database: SecretStr) -> AsyncIterator[None]:
    await execute(database, delete(Video))
    await execute(database, delete(ContentSource))
    yield
    await execute(database, delete(Video))
    await execute(database, delete(ContentSource))
