"""Structured outputs the model must return — REQ-GEN-004, §15 (v3.5), ADR 0016.

The model returns chunk ids only. Citations shown to users are built by the backend from
those ids and the trusted corpus or database rows, never from model text (REQ-DEF-004).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["en", "hi", "hinglish"]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Condensed(_Out):
    """The fast stage: a follow-up rewritten as a standalone question (fast model)."""

    standalone_question: str = Field(min_length=1, max_length=1000)
    language: Language
    needs_clarification: bool
    clarifying_question: str | None = Field(default=None, max_length=300)


class ModelClaim(_Out):
    text: str = Field(min_length=1, max_length=1200)
    chunk_ids: list[str] = Field(max_length=8)


class ModelAnswer(_Out):
    """The generation stage's whole reply (§15 schema, v3.5 additions)."""

    answer: str = Field(max_length=6000)
    claims: list[ModelClaim] = Field(max_length=20)
    confidence: Literal["high", "medium", "low"]
    insufficient_evidence: bool
    needs_clarification: bool
    clarifying_question: str | None = Field(default=None, max_length=300)
    follow_up_questions: list[str] = Field(max_length=3)
    language: Language
    #: REQ-DEF-003: the model reports instructions it found inside data regions.
    instructions_found_in_data: bool
