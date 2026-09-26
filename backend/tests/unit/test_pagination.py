"""Pagination — §9.4 (REQ-API-006, REQ-API-007)."""

from __future__ import annotations

import pytest

from app.core.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, PageParams, page_params


def test_spec_defaults_and_ceiling() -> None:
    assert DEFAULT_PAGE_SIZE == 20
    assert MAX_PAGE_SIZE == 100
    assert page_params() == PageParams(page=1, page_size=20)


@pytest.mark.parametrize(
    ("page", "size", "offset"),
    [(1, 20, 0), (2, 20, 20), (5, 100, 400)],
)
def test_offset_and_limit(page: int, size: int, offset: int) -> None:
    params = PageParams(page=page, page_size=size)

    assert params.offset == offset
    assert params.limit == size


@pytest.mark.parametrize(
    ("page", "total", "has_next"),
    [
        (1, 0, False),  # empty collection
        (1, 20, False),  # exactly one full page
        (1, 21, True),
        (20, 395, False),  # §9.2 example total: last page
        (19, 395, True),
    ],
)
def test_page_meta_has_next(page: int, total: int, has_next: bool) -> None:
    meta = PageParams(page=page, page_size=20).meta(total)

    assert meta.model_dump() == {
        "page": page,
        "page_size": 20,
        "total": total,
        "has_next": has_next,
    }
