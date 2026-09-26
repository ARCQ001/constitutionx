"""The §9.2 response envelope (REQ-API-002).

Every response body is one of three shapes::

    {"data": {...}, "meta": {...}}                       # one resource
    {"data": [...], "meta": {page, page_size, total, has_next}}  # a page
    {"error": {code, message, request_id, details}}      # any failure

The request id travels in the ``X-Request-ID`` header on every response and,
for errors, also in ``error.request_id``; success ``meta`` does not repeat it.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Envelope[DataT](_Strict):
    """A single resource."""

    data: DataT
    meta: dict[str, JsonValue] = Field(default_factory=dict)


class PageMeta(_Strict):
    """Pagination metadata — §9.4 (REQ-API-006)."""

    page: int
    page_size: int
    total: int
    has_next: bool


class PageEnvelope[ItemT](_Strict):
    """A bounded page of a collection (REQ-API-007: never unbounded)."""

    data: list[ItemT]
    meta: PageMeta


class ErrorDetail(_Strict):
    """One field-level problem. ``issue`` states the rule, never the input."""

    field: str
    issue: str


class ErrorBody(_Strict):
    code: str
    message: str
    request_id: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorEnvelope(_Strict):
    error: ErrorBody
