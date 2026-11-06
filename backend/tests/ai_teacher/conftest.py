"""Fixtures for the AI Teacher endpoints — §9.7 (v3.5), §10.8, ADR 0016.

The app, guarded test database, Redis database 15 and the signed-in ``reader`` come from the
Articles fixtures (behind the existing target guard). The AI runtime is replaced with fakes
(``tests.ai_fakes``): no provider is called. The approved source row and verified Articles
14 and 21 are synthetic rows carrying the committed corpus's document and version, so the
real committed chunks resolve against them. Every row is removed when a test ends.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, insert

from app.ai.corpus import corpus
from app.ai.runtime import AiRuntime
from app.core.config import Settings
from app.db.models.ai_teacher import AiThread, UserDocument
from app.db.models.content import Article, ContentSource
from app.db.models.enums import SourceType, VerificationStatus
from tests.ai_fakes import FakeProvider, FakeStore
from tests.articles.conftest import (
    REVIEWED_AT,
    app_for,
    auth_database_url,
    client_for,
    database,
    reader,
    test_database_url,
)
from tests.auth.conftest import AppFactory, ClientFactory, SignedIn, auth_settings, execute

__all__ = [
    "app_for",
    "auth_database_url",
    "auth_settings",
    "client_for",
    "database",
    "reader",
    "test_database_url",
]

BASE = "/api/v1/ai-teacher"
CHUNKS = corpus().chunks
A21 = next(c.chunk_id for c in CHUNKS.values() if c.article == "21")
A14 = next(c.chunk_id for c in CHUNKS.values() if c.article == "14")


@dataclass
class Ai:
    provider: FakeProvider
    store: FakeStore
    source_id: uuid.UUID
    database: SecretStr


@pytest.fixture
def ai_settings(auth_settings: Settings) -> Settings:
    return auth_settings.model_copy(
        update={
            "ai_teacher_enabled": True,
            "ai_documents_enabled": True,
            "gemini_api_key": SecretStr("test-placeholder-not-a-key"),
        }
    )


@pytest.fixture
def fakes() -> tuple[FakeProvider, FakeStore]:
    return FakeProvider(), FakeStore()


@pytest.fixture
def app(
    app_for: AppFactory, ai_settings: Settings, fakes: tuple[FakeProvider, FakeStore]
) -> FastAPI:
    built = app_for(ai_settings)
    built.state.ai_runtime = AiRuntime(*fakes)
    return built


@pytest.fixture
def client(app: FastAPI, client_for: ClientFactory) -> AsyncClient:
    return client_for(app)


async def _clear(database: SecretStr) -> None:
    await execute(database, delete(AiThread))
    await execute(database, delete(UserDocument))
    await execute(database, delete(Article))
    await execute(database, delete(ContentSource))


@pytest.fixture
async def ai(
    database: SecretStr, reader: SignedIn, fakes: tuple[FakeProvider, FakeStore]
) -> AsyncIterator[Ai]:
    await _clear(database)
    sample = next(iter(CHUNKS.values()))
    rows = await execute(
        database,
        insert(ContentSource)
        .values(
            authority="Fixture authority",
            document=sample.document,
            source_type=SourceType.CONSTITUTION,
            version=sample.version,
            effective_date=date(2026, 5, 1),
            checksum="sha256:" + "0" * 64,
            licence_note="Synthetic fixture source for AI Teacher tests.",
        )
        .returning(ContentSource.id),
    )
    source_id: uuid.UUID = rows[0]["id"]
    for number in ("14", "21"):
        await execute(
            database,
            insert(Article).values(
                number=number,
                part="III",
                title=f"Fixture {number}",
                official_text=f"Fixture text {number}",
                source_id=source_id,
                verification_status=VerificationStatus.VERIFIED,
                reviewer_id=reader.user_id,
                reviewed_at=REVIEWED_AT,
            ),
        )
    yield Ai(fakes[0], fakes[1], source_id, database)
    await _clear(database)
