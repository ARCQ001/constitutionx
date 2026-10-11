"""Learn module reads — ADR 0013 ("API contract", A5), REQ-CNT-003.

Read-only and deterministic: the service turns repository rows into the response
models and decides "not found". A module that exists but is not served is not found,
exactly like one that does not exist, so a draft's existence is never disclosed. The
not-found code is the existing ``RESOURCE_NOT_FOUND`` (A5).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.errors import AppError, ErrorCode
from app.core.pagination import PageParams
from app.repositories.learn_repo import LearnRepository
from app.schemas.envelope import PageEnvelope
from app.schemas.learn import LearnModuleArticle, LearnModuleDetail, LearnModuleListItem
from app.schemas.provenance import SourceProvenance

_LIST_FIELDS = tuple(LearnModuleListItem.model_fields)
_ARTICLE_FIELDS = tuple(LearnModuleArticle.model_fields)


@dataclass(frozen=True, slots=True)
class LearnModuleListQuery:
    """A validated ``GET /learn/modules`` request: paging only (ADR 0013)."""

    page: PageParams


class LearnService:
    """The Learn module read use cases, over one request's repository."""

    def __init__(self, repo: LearnRepository) -> None:
        self._repo = repo

    async def list_modules(self, query: LearnModuleListQuery) -> PageEnvelope[LearnModuleListItem]:
        """One bounded page of served modules and its §9.4 ``meta``."""
        total = await self._repo.count()
        rows = await self._repo.page(offset=query.page.offset, limit=query.page.limit)
        items = [LearnModuleListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_module(self, module_id: uuid.UUID) -> LearnModuleDetail:
        """A served module with its source and linked, served Articles;
        ``RESOURCE_NOT_FOUND`` otherwise."""
        found = await self._repo.find(module_id)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        module, source = found
        articles = [
            LearnModuleArticle(**dict(zip(_ARTICLE_FIELDS, row, strict=True)))
            for row in await self._repo.articles(module.id)
        ]
        return LearnModuleDetail(
            id=module.id,
            title=module.title,
            topic=module.topic,
            order_index=module.order_index,
            objective=module.objective,
            body=module.body,
            verification_status=module.verification_status,
            reviewed_at=module.reviewed_at,
            source_id=module.source_id,
            created_at=module.created_at,
            updated_at=module.updated_at,
            source=SourceProvenance.of(source),
            articles=articles,
        )
