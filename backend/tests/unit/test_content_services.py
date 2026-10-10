"""The Cases, Institutions and Concepts services over stub repositories — §9.8
(REQ-API-013); ADR 0012.

Each service passes the request through to its repository unchanged, maps rows
onto its response models, and turns "not served" into its own
``*_NOT_FOUND``. Every value is synthetic (REQ-AGT-003).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any, cast

import pytest

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.db.models.content import Case, Concept, ContentSource, Institution
from app.db.models.enums import SourceType, VerificationStatus
from app.repositories.cases_repo import CaseFilters, CasesRepository
from app.repositories.concepts_repo import ConceptsRepository
from app.repositories.institutions_repo import InstitutionsRepository
from app.services.cases_service import CaseListQuery, CasesService
from app.services.concepts_service import ConceptListQuery, ConceptsService
from app.services.institutions_service import InstitutionListQuery, InstitutionsService

NOW = datetime(2026, 10, 2, 9, 0, 0, tzinfo=UTC)
VERIFIED = VerificationStatus.VERIFIED


class _Stub:
    """Records every call; answers with canned rows, a total and a found pair."""

    def __init__(self, rows: list[Any] | None = None, found: Any = None, total: int = 0) -> None:
        self.rows, self.found, self.total = rows or [], found, total
        self.calls: list[tuple[Any, ...]] = []

    async def count(self, *args: Any) -> int:
        self.calls.append(("count", *args))
        return self.total

    async def page(self, *args: Any, **kwargs: Any) -> list[Any]:
        self.calls.append(("page", *args, kwargs))
        return self.rows

    async def find(self, row_id: uuid.UUID) -> Any:
        self.calls.append(("find", row_id))
        return self.found


def _source() -> ContentSource:
    return ContentSource(
        id=uuid.uuid4(),
        authority="Fixture authority",
        document="fixture-document",
        source_type=SourceType.CONSTITUTION,
        version="fixture-1",
        effective_date=date(2026, 5, 1),
        licence_note="Synthetic",
    )


def _governance(source: ContentSource) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "source_id": source.id,
        "verification_status": VERIFIED,
        "reviewer_id": uuid.uuid4(),
        "reviewed_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }


async def test_cases_pass_the_query_through_and_page() -> None:
    row = (uuid.uuid4(), "Fixture A", 1999, VERIFIED, NOW, uuid.uuid4())
    stub = _Stub(rows=[row], total=41)
    query = CaseListQuery(
        page=PageParams(page=3, page_size=2), year=1999, sort="year", descending=True
    )

    page = await CasesService(cast(CasesRepository, stub)).list_cases(query)

    filters = CaseFilters(year=1999)
    assert stub.calls == [
        ("count", filters),
        ("page", filters, {"sort": "year", "descending": True, "offset": 4, "limit": 2}),
    ]
    assert [(item.name, item.year) for item in page.data] == [("Fixture A", 1999)]
    assert page.meta.model_dump() == {"page": 3, "page_size": 2, "total": 41, "has_next": True}


@pytest.mark.parametrize(
    ("service_type", "repo_type", "query_type", "method"),
    [
        (InstitutionsService, InstitutionsRepository, InstitutionListQuery, "list_institutions"),
        (ConceptsService, ConceptsRepository, ConceptListQuery, "list_concepts"),
    ],
    ids=["institutions", "concepts"],
)
async def test_name_only_lists_pass_order_and_bounds_through(
    service_type: Any, repo_type: Any, query_type: Any, method: str
) -> None:
    row = (uuid.uuid4(), "Fixture A", VERIFIED, NOW, uuid.uuid4())
    stub = _Stub(rows=[row], total=1)
    service = service_type(cast(repo_type, stub))

    page = await getattr(service, method)(
        query_type(page=PageParams(page=2, page_size=5), descending=True)
    )

    assert stub.calls == [("count",), ("page", {"descending": True, "offset": 5, "limit": 5})]
    assert [item.name for item in page.data] == ["Fixture A"]
    assert page.meta.has_next is False


@pytest.mark.parametrize(
    ("service", "method", "code"),
    [
        (CasesService, "get_case", ErrorCode.CASE_NOT_FOUND),
        (InstitutionsService, "get_institution", ErrorCode.INSTITUTION_NOT_FOUND),
        (ConceptsService, "get_concept", ErrorCode.CONCEPT_NOT_FOUND),
    ],
    ids=["cases", "institutions", "concepts"],
)
async def test_an_unserved_row_is_its_resources_not_found(
    service: Any, method: str, code: ErrorCode
) -> None:
    row_id = uuid.uuid4()
    stub = _Stub(found=None)

    with pytest.raises(AppError) as caught:
        await getattr(service(stub), method)(row_id)

    assert caught.value.code is code
    assert stub.calls == [("find", row_id)]


async def test_details_carry_their_source_and_never_the_reviewer() -> None:
    source = _source()
    rows: list[tuple[Any, str, Any]] = [
        (CasesService, "get_case", Case(name="Fixture A", year=1999, **_governance(source))),
        (
            InstitutionsService,
            "get_institution",
            Institution(name="Fixture A", **_governance(source)),
        ),
        (ConceptsService, "get_concept", Concept(name="Fixture A", **_governance(source))),
    ]

    for service, method, row in rows:
        detail = await getattr(service(_Stub(found=(row, source))), method)(row.id)
        dumped = detail.model_dump(mode="json")
        assert "reviewer_id" not in dumped
        assert str(row.reviewer_id) not in repr(dumped)
        assert dumped["source"]["id"] == str(source.id)
        assert dumped["reviewed_at"] == dumped["created_at"] == "2026-10-02T09:00:00Z"
