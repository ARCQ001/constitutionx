"""Quiz use cases — §22 (REQ-QZ-001, REQ-QZ-003, REQ-QZ-005), §23, §9.5; spec v3.4, ADR 0014.

The service owns the request's transaction and commits once, when the work succeeded.

**Reads.** Only served quizzes and questions leave the repository; an unserved quiz is
404 ``RESOURCE_NOT_FOUND`` like an absent one. The detail's ``version`` digests the quiz
and its served questions (``app/domain/quiz/scoring.py``).

**Submitting an attempt** (``POST /quizzes/{id}/attempts``), in order:

1. The fingerprint is the canonical submission with its target quiz. A known key —
   cached result (Redis, non-authoritative), durable ``request_idempotency`` row, or an
   attempt written before migration 0008 — returns the original result (200) if the
   payload matches, else 409 ``CONFLICT_IDEMPOTENCY_KEY_REUSED``.
2. The quiz must be served (404), the ``version`` current (409
   ``CONFLICT_QUIZ_CHANGED``), and the choices exactly one valid answer per served
   question (400, naming ``answers.<n>.<field>``). Nothing is written, so the key stays
   free. The quiz and its served questions are then held ``FOR SHARE`` to the commit.
3. Under the account's totals lock the key is looked up again (a twin that committed
   meanwhile is answered as a repeat) and the served membership re-read: a question
   added since grading makes the submission stale (409).
4. In one transaction (REQ-XP-005): the attempt with its ``quiz_version``; each answer
   with the canonical choice, its correctness, and the key and explanation it was graded
   against; the quiz's progress item, merged forward; the XP (the full first-attempt
   award on the first completion, otherwise the reduced retake award); and the
   ``request_idempotency`` row with the XP awarded. Then the commit, then the cache.

**Replays** rebuild the result from the attempt's own rows only, never from current
questions. An attempt written before 0008 has no snapshot: ``history_available`` is
false, its choices, keys and explanations are ``null``, and its stored score, counts and
XP (found in the ledger by the attempt's instant) are returned unchanged.

Retakes are unlimited; only their XP is reduced and capped (REQ-XP-006).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.core.idempotency import Endpoint, ResultCache, fingerprint, key_reused
from app.core.pagination import PageParams
from app.db.models.enums import ContentType, ProgressStatus
from app.db.models.quiz import Answer, Question, QuizAttempt
from app.domain.gamification.xp_table import Activity, activity_id
from app.domain.quiz import scoring
from app.repositories.idempotency_repo import IdempotencyRepository
from app.repositories.progress_repo import ItemState, ProgressRepository
from app.repositories.quiz_repo import QuizRepository, StoredAnswer
from app.schemas.envelope import ErrorDetail, PageEnvelope
from app.schemas.jsonb.quiz import (
    BooleanAnswer,
    CorrectAnswer,
    GivenAnswer,
    GivenOptionIds,
    OptionIdsAnswer,
    QuestionOption,
    QuestionOptions,
)
from app.schemas.provenance import SourceProvenance
from app.schemas.quiz import (
    AnswerResult,
    QuizAttemptResult,
    QuizDetail,
    QuizListItem,
    QuizQuestion,
    QuizSubmission,
)
from app.services.gamification_service import GamificationService, Outcome, Rewards

_log = logging.getLogger("app.quiz")
_LIST_FIELDS = tuple(QuizListItem.model_fields)


@dataclass(frozen=True, slots=True)
class QuizListQuery:
    page: PageParams


@dataclass(frozen=True, slots=True)
class Submitted:
    result: QuizAttemptResult
    created: bool


@dataclass(frozen=True, slots=True)
class Graded:
    """A graded submission: what it was graded against and what it gave."""

    quiz_updated_at: datetime
    version: str
    questions: list[Question]
    choices: dict[uuid.UUID, GivenAnswer]
    result: scoring.Result


def _integrity_fault() -> AppError:
    _log.error("quiz_integrity_fault", extra={"error_code": ErrorCode.INTERNAL_ERROR.value})
    return AppError(ErrorCode.INTERNAL_ERROR)


def _keyed(question: Question) -> scoring.KeyedQuestion:
    """What grading needs from a served question; a malformed key is an integrity fault."""
    root = question.correct_answer.root
    if question.question_type is None:
        raise _integrity_fault()
    options = question.options.options if question.options is not None else None
    keyed = scoring.KeyedQuestion(
        id=question.id,
        question_type=question.question_type,
        option_ids=None if options is None else frozenset(o.id for o in options),
        correct_options=frozenset(root.option_ids) if isinstance(root, OptionIdsAnswer) else None,
        correct_boolean=root.boolean if isinstance(root, BooleanAnswer) else None,
    )
    if not scoring.is_well_formed(keyed):
        raise _integrity_fault()
    return keyed


def _shown(key: CorrectAnswer | None) -> OptionIdsAnswer | BooleanAnswer | None:
    if key is None:
        return None
    root = key.root
    return root if isinstance(root, OptionIdsAnswer | BooleanAnswer) else None


def _given(choice: scoring.Choice) -> GivenAnswer:
    """The canonical stored form of a choice: option ids unique and sorted."""
    if choice.option_ids is not None:
        return GivenAnswer(GivenOptionIds(option_ids=sorted(set(choice.option_ids))))
    return GivenAnswer(BooleanAnswer(boolean=bool(choice.boolean)))


def _served_options(question_type: object, options: object) -> list[QuestionOption] | None:
    """Options are shown for option questions only; a ``true_false`` question has none."""
    if question_type not in scoring.OPTION_TYPES or not isinstance(options, QuestionOptions):
        return None
    return list(options.options)


def _answer_result(answer: Answer) -> AnswerResult:
    """One stored answer as returned; a pre-0008 answer has only its correctness."""
    if answer.question_id is None:
        raise _integrity_fault()
    given = answer.given_answer.root if answer.given_answer is not None else None
    return AnswerResult(
        question_id=answer.question_id,
        given_answer=given,
        is_correct=bool(answer.is_correct),
        correct_answer=_shown(answer.correct_answer_snapshot),
        explanation=answer.explanation_snapshot,
    )


def _has_history(attempt: QuizAttempt, answers: list[Answer]) -> bool:
    return attempt.quiz_version is not None and all(
        a.given_answer is not None and a.correct_answer_snapshot is not None for a in answers
    )


def _fresh_result(
    attempt_id: uuid.UUID,
    quiz_id: uuid.UUID,
    graded: Graded,
    stored: list[StoredAnswer],
    at: datetime,
    xp_awarded: int,
) -> QuizAttemptResult:
    """A just-recorded attempt's result: exactly what a replay of it rebuilds."""
    result = graded.result
    return QuizAttemptResult(
        id=attempt_id,
        quiz_id=quiz_id,
        score=result.score,
        total=result.total,
        correct=result.correct,
        submitted_at=at,
        xp_awarded=xp_awarded,
        history_available=True,
        answers=[
            AnswerResult(
                question_id=a.question_id,
                given_answer=a.given_answer.root,
                is_correct=a.is_correct,
                correct_answer=_shown(a.correct_answer),
                explanation=a.explanation,
            )
            for a in stored
        ],
    )


class QuizService:
    """Quiz reads and attempts, within one database session and transaction."""

    def __init__(
        self,
        session: AsyncSession,
        repo: QuizRepository,
        progress: ProgressRepository,
        gamification: GamificationService,
        records: IdempotencyRepository,
        cache: ResultCache,
    ) -> None:
        self._session = session
        self._repo = repo
        self._progress = progress
        self._gamification = gamification
        self._records = records
        self._cache = cache

    async def list_quizzes(self, query: QuizListQuery) -> PageEnvelope[QuizListItem]:
        total = await self._repo.count()
        rows = await self._repo.page(offset=query.page.offset, limit=query.page.limit)
        items = [QuizListItem(**dict(zip(_LIST_FIELDS, row, strict=True))) for row in rows]
        return PageEnvelope(data=items, meta=query.page.meta(total))

    async def get_quiz(self, quiz_id: uuid.UUID) -> QuizDetail:
        found = await self._repo.find(quiz_id)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        quiz, source = found
        rows = await self._repo.questions(quiz.id)
        questions = [
            QuizQuestion(
                id=qid,
                question_type=qtype,
                prompt=prompt,
                options=_served_options(qtype, options),
                difficulty=difficulty,
            )
            for qid, qtype, prompt, options, difficulty, _ in rows
        ]
        return QuizDetail(
            id=quiz.id,
            title=quiz.title,
            topic=quiz.topic,
            difficulty=quiz.difficulty,
            version=scoring.version(quiz.id, quiz.updated_at, [(r[0], r[5]) for r in rows]),
            source=None if source is None else SourceProvenance.of(source),
            questions=questions,
        )

    async def submit(
        self, user_id: uuid.UUID, quiz_id: uuid.UUID, key: str, submission: QuizSubmission
    ) -> Submitted:
        """Grade and record one attempt, or answer a repeat of it; see the module docstring."""
        payload_fingerprint = fingerprint(submission.canonical(quiz_id))
        known = await self._known(user_id, quiz_id, key, payload_fingerprint, use_cache=True)
        if known is not None:
            return Submitted(known, created=False)
        graded = await self._graded(quiz_id, submission)
        rewards = await self._gamification.open(user_id)
        known = await self._known(user_id, quiz_id, key, payload_fingerprint, use_cache=False)
        if known is not None:  # a twin committed while this request waited for the lock
            return Submitted(known, created=False)
        await self._require_unchanged(quiz_id, graded)
        result = await self._record(rewards, quiz_id, key, payload_fingerprint, graded)
        await self._session.commit()
        await self._cache.put(
            Endpoint.QUIZ_ATTEMPTS,
            user_id,
            key,
            payload_fingerprint,
            result.model_dump(mode="json"),
        )
        return Submitted(result, created=True)

    async def _known(
        self,
        user_id: uuid.UUID,
        quiz_id: uuid.UUID,
        key: str,
        payload_fingerprint: str,
        *,
        use_cache: bool,
    ) -> QuizAttemptResult | None:
        """The original result for a key already used, None for a new key; 409 for a key
        used with another payload or another quiz."""
        if use_cache:
            cached = await self._cache.get(Endpoint.QUIZ_ATTEMPTS, user_id, key)
            if cached is not None:
                if cached.fingerprint != payload_fingerprint:
                    raise key_reused()
                return QuizAttemptResult.model_validate(cached.result)
        stored = await self._records.find(user_id, Endpoint.QUIZ_ATTEMPTS, key)
        if stored is not None:
            if stored.payload_fingerprint != payload_fingerprint:
                raise key_reused()
            attempt_id = stored.quiz_attempt_id
            attempt = None if attempt_id is None else await self._repo.attempt(attempt_id)
            if attempt is None:
                raise _integrity_fault()
            return await self._replay(attempt, stored.xp_awarded)
        legacy = await self._repo.attempt_by_key(user_id, key)  # written before 0008
        if legacy is None:
            return None
        if legacy.quiz_id != quiz_id:
            raise key_reused()
        return await self._replay(legacy, None)

    async def _graded(self, quiz_id: uuid.UUID, submission: QuizSubmission) -> Graded:
        """Grade against the served questions, held ``FOR SHARE`` to the commit."""
        found = await self._repo.find(quiz_id, share_lock=True)
        if found is None:
            raise AppError(ErrorCode.RESOURCE_NOT_FOUND)
        quiz = found[0]
        questions = list(await self._repo.keyed_questions(quiz_id))
        version = scoring.version(
            quiz.id, quiz.updated_at, [(q.id, q.updated_at) for q in questions]
        )
        if submission.version != version:
            raise AppError(ErrorCode.CONFLICT_QUIZ_CHANGED)
        keyed = [_keyed(q) for q in questions]
        choices = [
            scoring.Choice(
                c.question_id, None if c.option_ids is None else tuple(c.option_ids), c.boolean
            )
            for c in submission.answers
        ]
        problems = scoring.problems(keyed, choices)
        if problems:
            details = [ErrorDetail(field=p.field, issue=p.issue) for p in problems[:20]]
            raise AppError(ErrorCode.VALIDATION_FAILED, details=details)
        given = {c.question_id: _given(c) for c in choices}
        return Graded(quiz.updated_at, version, questions, given, scoring.grade(keyed, choices))

    async def _require_unchanged(self, quiz_id: uuid.UUID, graded: Graded) -> None:
        """409 if a question joined or left the served set since grading: row locks keep
        graded rows fixed but cannot stop an insert."""
        membership = await self._repo.served_membership(quiz_id)
        if scoring.version(quiz_id, graded.quiz_updated_at, membership) != graded.version:
            raise AppError(ErrorCode.CONFLICT_QUIZ_CHANGED)

    async def _record(
        self,
        rewards: Rewards,
        quiz_id: uuid.UUID,
        key: str,
        payload_fingerprint: str,
        graded: Graded,
    ) -> QuizAttemptResult:
        """The attempt, its answers, progress, XP and durable record, in one transaction."""
        result, user_id = graded.result, rewards.user_id
        attempt_id = await self._repo.insert_attempt(
            user_id=user_id,
            quiz_id=quiz_id,
            key=key,
            score=result.score,
            total=result.total,
            correct=result.correct,
            quiz_version=graded.version,
            at=rewards.now,
        )
        if attempt_id is None:  # the key was checked under the lock: never expected
            raise _integrity_fault()
        stored = [
            StoredAnswer(q.id, graded.choices[q.id], g.is_correct, q.correct_answer, q.explanation)
            for q, g in zip(graded.questions, result.graded, strict=True)
        ]
        await self._repo.insert_answers(attempt_id, stored, at=rewards.now)
        outcome = await self._progress_and_xp(rewards, quiz_id, result)
        await self._records.insert(
            user_id=user_id,
            endpoint=Endpoint.QUIZ_ATTEMPTS,
            key=key,
            payload_fingerprint=payload_fingerprint,
            content_type=ContentType.QUIZ,
            content_id=quiz_id,
            quiz_attempt_id=attempt_id,
            xp_awarded=outcome.xp_awarded,
            xp_total=outcome.xp_total,
            streak_days=outcome.streak_days,
            at=rewards.now,
        )
        return _fresh_result(attempt_id, quiz_id, graded, stored, rewards.now, outcome.xp_awarded)

    async def _progress_and_xp(
        self, rewards: Rewards, quiz_id: uuid.UUID, result: scoring.Result
    ) -> Outcome:
        """Merge the quiz's progress item forward and award XP."""
        user_id = rewards.user_id
        before = await self._progress.find_item(user_id, ContentType.QUIZ, quiz_id)
        completed = ItemState(ProgressStatus.COMPLETED, result.score, rewards.now)
        await self._progress.merge_item(
            user_id, ContentType.QUIZ, quiz_id, completed, at=rewards.now
        )
        if before is None or before.status is not ProgressStatus.COMPLETED:
            await self._gamification.award_first(
                rewards, Activity.QUIZ, quiz_id, correct=result.correct
            )
        else:
            await self._gamification.award_repeat(rewards, Activity.QUIZ, quiz_id)
        return await self._gamification.close(rewards)

    async def _replay(self, attempt: QuizAttempt, xp_awarded: int | None) -> QuizAttemptResult:
        """An earlier attempt's result from its own rows; nothing from current questions."""
        score, total, correct, at = (
            attempt.score,
            attempt.total,
            attempt.correct,
            attempt.submitted_at,
        )
        quiz_id = attempt.quiz_id
        if score is None or total is None or correct is None or at is None or quiz_id is None:
            raise _integrity_fault()
        answers = list(await self._repo.answers(attempt.id))
        if xp_awarded is None:  # pre-0008: the ledger rows its transaction wrote
            xp_awarded = await self._gamification.awarded_at(
                attempt.user_id, activity_id(Activity.QUIZ, quiz_id), at
            )
        return QuizAttemptResult(
            id=attempt.id,
            quiz_id=quiz_id,
            score=score,
            total=total,
            correct=correct,
            submitted_at=at,
            xp_awarded=xp_awarded,
            history_available=_has_history(attempt, answers),
            answers=[_answer_result(a) for a in answers],
        )
