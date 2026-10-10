"""Pagination, filtering and sorting — §9.4 (REQ-API-006, REQ-API-007), §9.8.

``?page=1&page_size=20``: pages start at 1, the default size is 20 and the
maximum is 100. A list endpoint takes :func:`page_params` as a dependency, so
an out-of-range value is rejected at the boundary as ``VALIDATION_FAILED``
before any query runs, and no collection is ever returned unbounded.

Filters and sorts are named and allow-listed (REQ-API-006): a list endpoint
declares its own, and :func:`reject_unexpected_params` refuses any other query
parameter, and any parameter given more than once, as ``VALIDATION_FAILED``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from typing import Annotated

from fastapi import Query, Request

from app.core.errors import AppError, ErrorCode
from app.schemas.envelope import ErrorDetail, PageMeta

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size

    def meta(self, total: int) -> PageMeta:
        """The §9.2 page ``meta`` for a collection of ``total`` items."""
        return PageMeta(
            page=self.page,
            page_size=self.page_size,
            total=total,
            has_next=self.page * self.page_size < total,
        )


def page_params(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> PageParams:
    """FastAPI dependency reading and bounding ``page`` and ``page_size``."""
    return PageParams(page=page, page_size=page_size)


#: The parameters every list endpoint accepts.
PAGE_PARAMS = frozenset({"page", "page_size"})


def reject_unexpected_params(request: Request, allowed: Collection[str]) -> None:
    """Refuse an undeclared query parameter, or one given more than once (§9.8).

    An undeclared name is the client's own text, so it is never repeated: the
    detail names the location ``query``, as for an undeclared body field. A
    repeated declared name is named, because it is the endpoint's own.
    """
    counts = Counter(name for name, _ in request.query_params.multi_items())
    details: list[ErrorDetail] = []
    if any(name not in allowed for name in counts):
        details.append(ErrorDetail(field="query", issue="contains a field that isn't allowed"))
    details += [
        ErrorDetail(field=name, issue="must be given only once")
        for name in sorted(counts)
        if name in allowed and counts[name] > 1
    ]
    if details:
        raise AppError(ErrorCode.VALIDATION_FAILED, details=details)
