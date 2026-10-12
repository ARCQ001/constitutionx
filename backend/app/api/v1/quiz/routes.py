"""Quiz endpoints — §9.7 ``GET /quizzes``, ``GET /quizzes/{id}``,
``POST /quizzes/{id}/attempts``; §22.

Thin, per §7.2, in the order of the other routes: bearer authentication first (401),
then validation (400, never echoing a value). The reads count against the "Content
reads" limit; attempts against "Quiz attempts" (20 per minute and 120 per hour per user,
spec v3.4 §9.6), checked after validation and before the idempotency lookup, so replays
count. Responses
keep ``Cache-Control: no-store`` (REQ-SEC-011).

No answer key or explanation leaves these routes before an attempt is submitted
(REQ-QZ-001). A new attempt is 201; a repeated ``Idempotency-Key`` is 200 with the
original result (REQ-QZ-005).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.api.v1.auth.dependencies import CurrentPrincipal
from app.api.v1.quiz.dependencies import ListQuery, Service
from app.api.v1.responses import error_responses
from app.core.deps import get_rate_limiter
from app.core.idempotency import idempotency_key
from app.core.rate_limit import RateLimiter
from app.schemas.envelope import Envelope, PageEnvelope
from app.schemas.quiz import QuizAttemptResult, QuizDetail, QuizListItem, QuizSubmission

router = APIRouter(prefix="/quizzes", tags=["quiz"])

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
QuizId = Annotated[uuid.UUID, Path(alias="id")]
Key = Annotated[str, Depends(idempotency_key)]

#: 201 for a new attempt, 200 for a repeated key, and the error envelopes.
_ATTEMPT_RESPONSES = error_responses(400, 401, 404, 409, 429, 503)
_ATTEMPT_RESPONSES[200] = {"model": Envelope[QuizAttemptResult], "description": "A repeat"}


@router.get(
    "",
    response_model=PageEnvelope[QuizListItem],
    responses=error_responses(400, 401, 429, 503),
    summary="List quizzes",
)
async def list_quizzes(
    principal: CurrentPrincipal, query: ListQuery, limiter: Limiter, service: Service
) -> PageEnvelope[QuizListItem]:
    """200 with one page of served quizzes."""
    await limiter.check_content_read(principal.user_id)
    return await service.list_quizzes(query)


@router.get(
    "/{id}",
    response_model=Envelope[QuizDetail],
    responses=error_responses(400, 401, 404, 429, 503),
    summary="A quiz, without its answers",
)
async def get_quiz(
    principal: CurrentPrincipal, quiz_id: QuizId, limiter: Limiter, service: Service
) -> Envelope[QuizDetail]:
    """200 with the quiz and its served questions; 404 ``RESOURCE_NOT_FOUND`` otherwise."""
    await limiter.check_content_read(principal.user_id)
    return Envelope(data=await service.get_quiz(quiz_id))


@router.post(
    "/{id}/attempts",
    status_code=201,
    response_model=Envelope[QuizAttemptResult],
    responses=_ATTEMPT_RESPONSES,
    summary="Submit a quiz attempt",
)
async def submit_quiz_attempt(
    principal: CurrentPrincipal,
    quiz_id: QuizId,
    key: Key,
    submission: QuizSubmission,
    response: Response,
    limiter: Limiter,
    service: Service,
) -> Envelope[QuizAttemptResult]:
    """201 with the graded attempt; 200 with the original result for a repeated key."""
    await limiter.check_quiz_attempt(principal.user_id)
    submitted = await service.submit(principal.user_id, quiz_id, key, submission)
    if not submitted.created:
        response.status_code = 200
    return Envelope(data=submitted.result, meta={"replayed": not submitted.created})
