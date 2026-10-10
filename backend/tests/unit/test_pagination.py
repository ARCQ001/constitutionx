"""Pagination, filtering and sorting — §9.4 (REQ-API-006, REQ-API-007), §9.8."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from app.core.errors import AppError, ErrorCode
from app.core.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PAGE_PARAMS,
    PageParams,
    page_params,
    reject_unexpected_params,
)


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


ALLOWED = PAGE_PARAMS | {"part", "sort"}


def _request(query: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode()})


def _refused(query: str) -> list[dict[str, str]]:
    with pytest.raises(AppError) as caught:
        reject_unexpected_params(_request(query), ALLOWED)
    assert caught.value.code is ErrorCode.VALIDATION_FAILED
    return [detail.model_dump() for detail in caught.value.details]


@pytest.mark.parametrize(
    "query", ["", "page=2", "page=1&page_size=5&part=III&sort=-number", "part="]
)
def test_declared_parameters_given_once_pass(query: str) -> None:
    reject_unexpected_params(_request(query), ALLOWED)


def test_an_undeclared_parameter_is_named_by_location_only() -> None:
    assert _refused("part=III&secret%3Cb%3E=1&other=2") == [
        {"field": "query", "issue": "contains a field that isn't allowed"}
    ]


def test_a_repeated_parameter_is_named_once_each_in_order() -> None:
    assert _refused("sort=a&part=III&sort=b&part=IV&page=1") == [
        {"field": "part", "issue": "must be given only once"},
        {"field": "sort", "issue": "must be given only once"},
    ]


def test_both_problems_are_reported_together() -> None:
    assert _refused("x=1&page=1&page=2") == [
        {"field": "query", "issue": "contains a field that isn't allowed"},
        {"field": "page", "issue": "must be given only once"},
    ]
