"""'Summarize with AI' for an Article: no model call for omitted Articles, every clause kept,
source notices copied, one generation per key, honest limit and failure codes."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

from app.ai.client import AiTimeout, AiUnavailable, Generated, Usage
from app.ai.runtime import AiRuntime
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.schemas.constitution import ArticleReading
from app.schemas.jsonb.constitution import SourceNotes
from app.services.article_summary_service import (
    ArticleSummaryService,
    ClauseSummary,
    SummaryDraft,
    clause_refs,
)

USAGE = Usage("fake-model", 10, 5, 0, 1)
ARTICLE_ID = uuid.uuid4()
TEXT_19 = (
    "19. Protection of certain rights.—(1) All citizens shall have the right—\n"
    "(a) to freedom of speech and expression;\n(2) Nothing in sub-clause (a) of clause (1) "
    "shall affect the operation of any existing law.\n(3) Nothing in sub-clause (b) ..."
)


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def exists(self, key: str) -> int:
        return int(key in self.data)


class FakeRedisClient:
    def __init__(self) -> None:
        self.redis = FakeRedis()

    async def run(self, operation: Callable[[Any], Awaitable[Any]]) -> Any:
        return await operation(self.redis)


class FakeLimiter:
    def __init__(self, refuse: bool = False) -> None:
        self.checks = 0
        self.refuse = refuse

    async def check_ai_teacher(self, user_id: uuid.UUID) -> None:
        self.checks += 1
        if self.refuse:
            raise AppError(ErrorCode.RATE_LIMITED)


class FakeConstitution:
    def __init__(self, article: ArticleReading) -> None:
        self.article_row = article

    async def article(self, article_id: uuid.UUID) -> ArticleReading:
        return self.article_row


class Provider:
    def __init__(self, *replies: SummaryDraft | Exception, delay: float = 0) -> None:
        self.replies = list(replies)
        self.calls: list[str] = []
        self.delay = delay

    async def generate_json(self, *, system: str, content: str, schema: Any, fast: bool = False):  # type: ignore[no-untyped-def]
        self.calls.append(content)
        await asyncio.sleep(self.delay)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Generated(reply, USAGE)

    async def embed(self, texts: list[str], *, kind: str, titles: list[str] | None = None):  # type: ignore[no-untyped-def]
        raise AssertionError("no embeddings")


def article(text: str = TEXT_19, status: str = "text_printed", notes: Any = None) -> ArticleReading:
    return ArticleReading.model_construct(
        id=ARTICLE_ID, number="19", title="Protection of certain rights", part="III",
        legal_status=status, official_text=text, notes=notes,
    )  # fmt: skip


def draft(*refs: str) -> SummaryDraft:
    return SummaryDraft(
        meaning="Citizens have certain freedoms.", concerns="Citizens and the State.",
        conditions=[], exceptions=["Existing laws under clause (2)."],
        clauses=[ClauseSummary(ref=r, summary=f"Clause {r}.") for r in refs],
        example="Suppose a citizen writes a newspaper article ...",
    )  # fmt: skip


def settings(enabled: bool = True) -> Settings:
    # Only the fields the service reads; a full Settings needs the deployment's secrets.
    return SimpleNamespace(  # type: ignore[return-value]
        ai_teacher_enabled=enabled,
        gemini_model="fake-model",
        gemini_temperature=0.2,
        gemini_thinking_level="low",
    )


def service(
    provider: Provider | None, row: ArticleReading | None = None, **kw: Any
) -> tuple[ArticleSummaryService, FakeRedisClient, FakeLimiter]:
    redis, limiter = FakeRedisClient(), FakeLimiter(kw.pop("refuse", False))
    runtime = None if provider is None else AiRuntime(provider, None)  # type: ignore[arg-type]
    svc = ArticleSummaryService(
        FakeConstitution(row or article()),  # type: ignore[arg-type]
        kw.pop("settings", settings()),
        redis,  # type: ignore[arg-type]
        runtime,
        limiter,  # type: ignore[arg-type]
    )
    return svc, redis, limiter


def test_clause_refs_are_top_level_numbers_in_order() -> None:
    assert clause_refs(TEXT_19) == ["(1)", "(2)", "(3)"]
    assert clause_refs("21. Protection of life.—No person shall ...") == []
    # As the source prints Article 19(2): behind a footnote marker and an inserted-text bracket.
    assert clause_refs("19. x.—(1) a\n[^4][(2) b\n(3) c") == ["(1)", "(2)", "(3)"]


async def test_an_omitted_article_gets_its_status_and_no_model_call() -> None:
    provider = Provider()
    text = "31. [Compulsory acquisition of property.] Omitted by the Constitution ..."
    svc, _, limiter = service(provider, article(text, status="omitted"))
    result = await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert result.omitted and result.model is None and "omitted" in result.meaning
    assert provider.calls == [] and limiter.checks == 0


async def test_a_summary_keeps_every_clause_and_lists_the_ones_the_model_missed() -> None:
    provider = Provider(draft("(1)", "(2)"))
    svc, _, _ = service(provider)
    result = await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert [c.ref for c in result.clauses] == ["(1)", "(2)"]
    assert result.unsummarised_clauses == ["(3)"]
    assert "not the official text" in result.label
    assert "official_text" in provider.calls[0] and "(3)" in provider.calls[0]


async def test_source_notices_are_copied_not_generated() -> None:
    notes = SourceNotes(
        omitted_headings=[], unanchored_notes=[], orphan_markers=[], omission_evidence=None,
        visual_check=["the dash after clause (1) is printed"], source_gaps=[],
    )  # fmt: skip
    svc, _, _ = service(Provider(draft("(1)", "(2)", "(3)")), article(notes=notes))
    result = await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert result.source_notices == [
        "Checked against the printed page: the dash after clause (1) is printed"
    ]


async def test_a_second_request_is_served_from_the_cache() -> None:
    provider = Provider(draft("(1)", "(2)", "(3)"))
    svc, _, limiter = service(provider)
    first = await svc.summarize(uuid.uuid4(), ARTICLE_ID, "hinglish")
    second = await svc.summarize(uuid.uuid4(), ARTICLE_ID, "hinglish")
    assert not first.cached and second.cached and len(provider.calls) == 1
    assert limiter.checks == 1  # the per-user limit counts model calls only
    assert "not an official translation" in second.label


async def test_another_language_or_changed_text_is_a_new_summary() -> None:
    provider = Provider(draft("(1)", "(2)", "(3)"), draft("(1)", "(2)", "(3)"), draft("(1)"))
    svc, _, _ = service(provider)
    await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    await svc.summarize(uuid.uuid4(), ARTICLE_ID, "hi")
    svc._constitution = FakeConstitution(article("19. Changed.—(1) New text."))  # type: ignore[assignment]
    await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert len(provider.calls) == 3


async def test_concurrent_requests_make_one_model_call() -> None:
    provider = Provider(draft("(1)", "(2)", "(3)"), delay=0.3)
    svc, _, _ = service(provider)
    a, b = await asyncio.gather(
        svc.summarize(uuid.uuid4(), ARTICLE_ID, "en"), svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    )
    assert len(provider.calls) == 1 and {a.cached, b.cached} == {False, True}


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (AiUnavailable("daily generation ceiling reached"), ErrorCode.RATE_LIMITED),
        (AiUnavailable("the model call failed (500)"), ErrorCode.UPSTREAM_UNAVAILABLE),
        (AiTimeout("the model timed out"), ErrorCode.AI_UPSTREAM_TIMEOUT),
    ],
)
async def test_failures_are_honest_and_release_the_lock(error: Exception, code: ErrorCode) -> None:
    svc, redis, _ = service(Provider(error))
    with pytest.raises(AppError) as raised:
        await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert raised.value.code is code
    assert not any(k.endswith(":lock") for k in redis.redis.data)


async def test_switched_off_or_unconfigured_is_a_503_without_a_call() -> None:
    for svc in (service(Provider(), settings=settings(False))[0], service(None)[0]):
        with pytest.raises(AppError) as raised:
            await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
        assert raised.value.code is ErrorCode.UPSTREAM_UNAVAILABLE


async def test_the_user_limit_refuses_before_any_model_call() -> None:
    provider = Provider(draft("(1)"))
    svc, _, _ = service(provider, refuse=True)
    with pytest.raises(AppError):
        await svc.summarize(uuid.uuid4(), ARTICLE_ID, "en")
    assert provider.calls == []
