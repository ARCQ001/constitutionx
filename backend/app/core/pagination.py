"""Pagination — §9.4 (REQ-API-006, REQ-API-007).

``?page=1&page_size=20``: pages start at 1, the default size is 20 and the
maximum is 100. A list endpoint takes :func:`page_params` as a dependency, so
an out-of-range value is rejected at the boundary as ``VALIDATION_FAILED``
before any query runs, and no collection is ever returned unbounded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Query

from app.schemas.envelope import PageMeta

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
