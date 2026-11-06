"""The only place Gemini is called — REQ-AI-003, REQ-GEN-004/005, REQ-COST-005; ADR 0016.

Two operations, both async with a hard per-call timeout:

- :meth:`GeminiClient.generate_json` — one structured-output call: a trusted system
  instruction, the data regions as user content, a JSON schema, and the configured model,
  temperature, thinking level and output cap. The reply is parsed and validated against the
  Pydantic model the caller names; anything else is :class:`AiOutputInvalid`. No free text is
  ever returned to a caller (REQ-GEN-004).
- :meth:`GeminiClient.embed` — embeddings for retrieval, with ``gemini-embedding-2``'s task
  prefixes (it takes no ``task_type``) and the configured output dimension.

Every call reports token usage and latency (:class:`Usage`) for the metrics of REQ-COST-005.
The API key is read from settings once; it is never logged, and errors carry no request
content. Tests use :class:`AiProvider` fakes; nothing here runs without a key.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.core.config import Settings

T = TypeVar("T", bound=BaseModel)
#: Server errors worth one retry (a quota error, 429, is never retried).
TRANSIENT = frozenset({500, 502, 503})
RETRY_DELAY_SECONDS = 2.0


class AiError(Exception):
    """A provider failure, reduced to a safe category; never carries prompt content."""


class AiUnavailable(AiError):
    """Not configured, switched off, over a ceiling, or the provider failed."""


class AiTimeout(AiError):
    """The call exceeded its timeout (AI_UPSTREAM_TIMEOUT)."""


class AiOutputInvalid(AiError):
    """The reply was not valid JSON for the requested schema."""


@dataclass(frozen=True)
class Usage:
    model: str
    tokens_in: int
    tokens_out: int
    thought_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class Generated[M: BaseModel]:
    value: M
    usage: Usage


class Meter(Protocol):
    """Counts one outbound attempt against the daily ceilings (``app/ai/quota.py``)."""

    async def consume(self, kind: Literal["generation", "embedding"], amount: int = 1) -> None: ...


class AiProvider(Protocol):
    async def generate_json(
        self,
        *,
        system: str,
        content: str,
        schema: type[T],
        fast: bool = False,
    ) -> Generated[T]: ...

    async def embed(
        self, texts: list[str], *, kind: str, titles: list[str] | None = None
    ) -> tuple[list[list[float]], Usage]: ...


def query_text(text: str) -> str:
    """``gemini-embedding-2`` retrieval-query prefix (it accepts no ``task_type``)."""
    return f"task: search result | query: {text}"


def document_text(text: str, title: str | None) -> str:
    """``gemini-embedding-2`` retrieval-document prefix."""
    return f"title: {title or 'none'} | text: {text}"


class GeminiClient:
    """:class:`AiProvider` over the Gemini API (``google-genai``, async)."""

    def __init__(self, settings: Settings, meter: Meter | None = None) -> None:
        if settings.gemini_api_key is None:
            raise AiUnavailable("Gemini is not configured")
        self._settings = settings
        self._meter = meter
        self._timeout_ms = settings.gemini_timeout_seconds * 1000
        self._client = genai.Client(
            api_key=settings.gemini_api_key.get_secret_value(),
            http_options=types.HttpOptions(timeout=self._timeout_ms),
        )

    async def generate_json(
        self,
        *,
        system: str,
        content: str,
        schema: type[T],
        fast: bool = False,
    ) -> Generated[T]:
        s = self._settings
        model = s.gemini_fast_model if fast else s.gemini_model
        level = (
            "minimal" if fast and "lite" in model else ("low" if fast else s.gemini_thinking_level)
        )
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=s.gemini_temperature,
            max_output_tokens=s.gemini_max_output_tokens,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel(level.upper())),
        )
        started = time.perf_counter()
        response = None
        for attempt in (1, 2):
            if self._meter is not None:
                await self._meter.consume("generation")  # every attempt, retries included
            try:
                response = await self._client.aio.models.generate_content(
                    model=model, contents=content, config=config
                )
                break
            except genai_errors.APIError as error:
                if error.code in (408, 504):
                    raise AiTimeout("the model timed out") from None
                # One bounded retry for a transient server error; never for quota (429) or
                # any other client error, and never to another (paid) model.
                if error.code in TRANSIENT and attempt == 1:
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                    continue
                raise AiUnavailable(f"the model call failed ({error.code})") from None
            except TimeoutError:
                raise AiTimeout("the model timed out") from None
        assert response is not None
        usage = _usage(model, response.usage_metadata, started)
        try:
            value = schema.model_validate_json(response.text or "")
        except ValidationError:
            raise AiOutputInvalid("the reply did not match the schema") from None
        return Generated(value, usage)

    async def embed(
        self, texts: list[str], *, kind: str, titles: list[str] | None = None
    ) -> tuple[list[list[float]], Usage]:
        s = self._settings
        if kind == "query":
            contents = [query_text(t) for t in texts]
        else:
            named: list[str | None] = list(titles) if titles else [None] * len(texts)
            contents = [document_text(t, named[i]) for i, t in enumerate(texts)]
        if self._meter is not None:
            await self._meter.consume("embedding")  # one request, whatever its batch size
        started = time.perf_counter()
        try:
            response = await self._client.aio.models.embed_content(
                model=s.embedding_model,
                # One Content per text: given a plain list of strings, gemini-embedding-2 (a
                # multimodal model) returns ONE combined embedding (observed live 2026-10-18).
                contents=[types.Content(parts=[types.Part(text=c)]) for c in contents],
                config=types.EmbedContentConfig(output_dimensionality=s.embedding_dim),
            )
        except genai_errors.APIError as error:
            raise AiUnavailable(f"the embedding call failed ({error.code})") from None
        except TimeoutError:
            raise AiTimeout("the embedding call timed out") from None
        vectors = [list(e.values or []) for e in response.embeddings or []]
        if len(vectors) != len(texts) or any(len(v) != s.embedding_dim for v in vectors):
            raise AiOutputInvalid("unexpected embedding shape")
        latency = int((time.perf_counter() - started) * 1000)
        return vectors, Usage(s.embedding_model, sum(len(c) // 4 for c in contents), 0, 0, latency)


def _usage(
    model: str, meta: types.GenerateContentResponseUsageMetadata | None, started: float
) -> Usage:
    latency = int((time.perf_counter() - started) * 1000)
    if meta is None:
        return Usage(model, 0, 0, 0, latency)
    return Usage(
        model,
        meta.prompt_token_count or 0,
        meta.candidates_token_count or 0,
        meta.thoughts_token_count or 0,
        latency,
    )
