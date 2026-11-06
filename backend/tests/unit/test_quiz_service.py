"""Quiz reads and attempts — REQ-QZ-001, REQ-QZ-003, REQ-QZ-005, REQ-XP-006; durable
idempotency and attempt history (spec v3.4, ADR 0014). No database.

In-memory repositories keep the database's rules (one attempt and one durable record per
key, forward-only progress, one ledger row per key, answers stored with their snapshot).
The real SQL, locks and races run in ``tests/progress/``.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.core.errors import AppError, ErrorCode
from app.db.models.enums import ContentType, QuestionType, QuizStatus, VerificationStatus
from app.db.models.quiz import Answer, Question, Quiz, QuizAttempt
from app.domain.gamification.xp_table import (
    FIRST_AWARD,
    QUIZ_CORRECT_ANSWER_BONUS,
    REPEAT_AWARD,
    Activity,
)
from app.domain.quiz import scoring
from app.repositories.quiz_repo import StoredAnswer
from app.schemas.jsonb.quiz import CorrectAnswer, QuestionOptions
from app.schemas.quiz import QuizSubmission
from app.services.gamification_service import GamificationService
from app.services.quiz_service import QuizService
from tests.unit.reward_fakes import (
    NOW,
    FakeCache,
    FakeGamificationRepo,
    FakeProgressRepo,
    FakeRecords,
    FakeSession,
)

USER = uuid.UUID(int=1)
QUIZ_ID = uuid.UUID(int=10)
UPDATED = datetime(2026, 10, 1, tzinfo=UTC)


def _question(
    n: int, kind: QuestionType, answer: dict[str, Any], options: list[str] | None
) -> Question:
    return Question(
        id=uuid.UUID(int=100 + n),
        quiz_id=QUIZ_ID,
        question_type=kind,
        prompt=f"Fixture prompt {n}",
        options=None
        if options is None
        else QuestionOptions.model_validate(
            {"options": [{"id": o, "text": f"Fixture option {o}"} for o in options]}
        ),
        correct_answer=CorrectAnswer.model_validate(answer),
        explanation=f"Fixture explanation {n}",
        difficulty=None,
        verification_status=VerificationStatus.VERIFIED,
        created_at=UPDATED + timedelta(seconds=n),
        updated_at=UPDATED,
    )


def _questions() -> list[Question]:
    """Fresh rows per test: a test may edit them."""
    return [
        _question(1, QuestionType.MCQ, {"option_ids": ["b", "c"]}, ["a", "b", "c"]),
        _question(2, QuestionType.TRUE_FALSE, {"boolean": True}, None),
    ]


QUESTIONS = _questions()  # identities and times only; never mutated


@dataclass
class FakeQuizRepo:
    served: bool = True
    rows: list[Question] = field(default_factory=_questions)
    attempts: dict[uuid.UUID, QuizAttempt] = field(default_factory=dict)
    stored: dict[uuid.UUID, list[Answer]] = field(default_factory=dict)
    share_locks: list[bool] = field(default_factory=list)
    extra_member: bool = False

    async def find(
        self, quiz_id: uuid.UUID, *, share_lock: bool = False
    ) -> tuple[Quiz, None] | None:
        self.share_locks.append(share_lock)
        if not self.served or quiz_id != QUIZ_ID:
            return None
        quiz = Quiz(
            id=QUIZ_ID, title="Fixture quiz", status=QuizStatus.PUBLISHED, updated_at=UPDATED
        )
        return quiz, None

    async def questions(self, _quiz_id: uuid.UUID) -> list[tuple[Any, ...]]:
        return [
            (q.id, q.question_type, q.prompt, q.options, q.difficulty, q.updated_at)
            for q in self.rows
        ]

    async def keyed_questions(self, _quiz_id: uuid.UUID) -> list[Question]:
        return self.rows

    async def served_membership(self, _quiz_id: uuid.UUID) -> list[tuple[uuid.UUID, datetime]]:
        members = [(q.id, q.updated_at) for q in self.rows]
        if self.extra_member:  # a question inserted after grading
            members.append((uuid.UUID(int=999), NOW))
        return members

    async def attempt(self, attempt_id: uuid.UUID) -> QuizAttempt | None:
        return self.attempts.get(attempt_id)

    async def attempt_by_key(self, _user_id: uuid.UUID, key: str) -> QuizAttempt | None:
        return next((a for a in self.attempts.values() if a.idempotency_key == key), None)

    async def insert_attempt(self, *, key: str, at: datetime, **values: Any) -> uuid.UUID | None:
        attempt = QuizAttempt(id=uuid.uuid4(), idempotency_key=key, submitted_at=at, **values)
        self.attempts[attempt.id] = attempt
        return attempt.id

    async def insert_answers(
        self,
        attempt_id: uuid.UUID,
        answers: Sequence[StoredAnswer],
        *,
        at: datetime,  # noqa: ARG002
    ) -> None:
        self.stored[attempt_id] = [
            Answer(
                attempt_id=attempt_id,
                question_id=a.question_id,
                given_answer=a.given_answer,
                is_correct=a.is_correct,
                correct_answer_snapshot=a.correct_answer,
                explanation_snapshot=a.explanation,
            )
            for a in answers
        ]

    async def answers(self, attempt_id: uuid.UUID) -> list[Answer]:
        return self.stored.get(attempt_id, [])


@dataclass
class World:
    service: QuizService
    repo: FakeQuizRepo
    rewards: FakeGamificationRepo
    progress: FakeProgressRepo
    records: FakeRecords
    cache: FakeCache
    session: FakeSession


@pytest.fixture
def world() -> World:
    repo, rewards, progress = FakeQuizRepo(), FakeGamificationRepo(), FakeProgressRepo()
    records, cache, session = FakeRecords(), FakeCache(), FakeSession()
    gamification = GamificationService(rewards, clock=lambda: NOW)  # type: ignore[arg-type]
    service = QuizService(session, repo, progress, gamification, records, cache)  # type: ignore[arg-type]
    return World(service, repo, rewards, progress, records, cache, session)


def _version() -> str:
    return scoring.version(QUIZ_ID, UPDATED, [(q.id, q.updated_at) for q in QUESTIONS])


def _submission(
    mcq: list[str] | None = None, boolean: bool = True, *, reverse: bool = False, **changes: Any
) -> QuizSubmission:
    answers = [
        {"question_id": str(QUESTIONS[0].id), "option_ids": mcq or ["c", "b"]},
        {"question_id": str(QUESTIONS[1].id), "boolean": boolean},
    ]
    body: dict[str, Any] = {
        "version": _version(),
        "answers": list(reversed(answers)) if reverse else answers,
    }
    return QuizSubmission.model_validate({**body, **changes})


async def _submit(
    world: World, key: str, submission: QuizSubmission, quiz: uuid.UUID = QUIZ_ID
) -> Any:
    return await world.service.submit(USER, quiz, key, submission)


async def test_the_detail_carries_no_answer_key_or_explanation(world: World) -> None:
    detail = await world.service.get_quiz(QUIZ_ID)
    text = detail.model_dump_json()

    assert detail.version == _version()
    assert "Fixture explanation" not in text and "correct" not in text
    assert detail.questions[1].options is None  # true_false shows no options
    assert world.repo.share_locks == [False]  # reads take no lock


async def test_an_unserved_quiz_is_404(world: World) -> None:
    world.repo.served = False

    with pytest.raises(AppError) as raised:
        await world.service.get_quiz(QUIZ_ID)
    assert raised.value.code is ErrorCode.RESOURCE_NOT_FOUND
    with pytest.raises(AppError) as raised:
        await _submit(world, "key-00000001", _submission())
    assert raised.value.code is ErrorCode.RESOURCE_NOT_FOUND


async def test_a_first_attempt_stores_choices_snapshot_record_and_xp(world: World) -> None:
    submitted = await _submit(world, "key-00000001", _submission(boolean=False))

    result = submitted.result
    assert submitted.created and result.history_available
    assert (result.correct, result.total, result.score) == (1, 2, Decimal("50.00"))
    assert result.xp_awarded == FIRST_AWARD[Activity.QUIZ] + QUIZ_CORRECT_ANSWER_BONUS
    assert result.answers[0].given_answer.model_dump() == {"option_ids": ["b", "c"]}  # canonical
    assert result.answers[1].model_dump() == {
        "question_id": QUESTIONS[1].id,
        "given_answer": {"boolean": False},
        "is_correct": False,
        "correct_answer": {"boolean": True},
        "explanation": "Fixture explanation 2",
    }
    (attempt,) = world.repo.attempts.values()
    assert attempt.quiz_version == _version()
    (record,) = world.records.rows.values()
    assert (record.quiz_attempt_id, record.content_type, record.xp_awarded) == (
        attempt.id,
        ContentType.QUIZ,
        result.xp_awarded,
    )
    assert world.session.commits == 1 and world.repo.share_locks == [True]


@pytest.mark.parametrize("cache_lost", [False, True], ids=["cached", "cache lost"])
async def test_a_repeated_key_returns_the_original_result(world: World, cache_lost: bool) -> None:
    first = (await _submit(world, "key-00000001", _submission())).result
    if cache_lost:
        world.cache.lost()

    again = await _submit(world, "key-00000001", _submission(reverse=True, mcq=["b", "c"]))

    assert not again.created and again.result == first  # answer and option order are free
    assert (world.session.commits, len(world.repo.attempts)) == (1, 1)


@pytest.mark.parametrize("cache_lost", [False, True], ids=["cached", "cache lost"])
async def test_a_key_reused_with_other_answers_version_or_quiz_is_409(
    world: World, cache_lost: bool
) -> None:
    await _submit(world, "key-00000001", _submission())
    if cache_lost:
        world.cache.lost()

    for call in (
        _submit(world, "key-00000001", _submission(boolean=False)),
        _submit(world, "key-00000001", _submission(version="f" * 64)),
        _submit(world, "key-00000001", _submission(), quiz=uuid.uuid4()),
    ):
        with pytest.raises(AppError) as raised:
            await call
        assert raised.value.code is ErrorCode.CONFLICT_IDEMPOTENCY_KEY_REUSED


async def test_a_replay_is_stable_after_the_questions_are_edited(world: World) -> None:
    first = (await _submit(world, "key-00000001", _submission())).result
    world.cache.lost()
    for question in world.repo.rows:  # rewritten keys and explanations
        question.correct_answer = CorrectAnswer.model_validate({"boolean": False})
        question.explanation = "Fixture explanation rewritten"
        question.updated_at = NOW + timedelta(days=1)

    again = (await _submit(world, "key-00000001", _submission())).result

    assert again == first  # nothing comes from the current questions


async def test_a_legacy_attempt_replays_its_known_score_and_award_only(world: World) -> None:
    """Written before 0008: no record, no version, no choices or snapshots."""
    legacy = QuizAttempt(
        id=uuid.uuid4(),
        user_id=USER,
        quiz_id=QUIZ_ID,
        score=Decimal("50.00"),
        total=2,
        correct=1,
        submitted_at=NOW - timedelta(days=3),
        idempotency_key="key-legacy-01",
    )
    world.repo.attempts[legacy.id] = legacy
    world.repo.stored[legacy.id] = [
        Answer(attempt_id=legacy.id, question_id=q.id, is_correct=n == 0)
        for n, q in enumerate(QUESTIONS)
    ]
    award = await _record_legacy_award(world, legacy)

    replay = (await _submit(world, "key-legacy-01", _submission())).result

    assert not replay.history_available
    assert (replay.score, replay.correct, replay.total, replay.xp_awarded) == (
        Decimal("50.00"),
        1,
        2,
        award,
    )
    assert all(
        (a.given_answer, a.correct_answer, a.explanation) == (None, None, None)
        for a in replay.answers
    )
    assert [a.is_correct for a in replay.answers] == [True, False]


async def _record_legacy_award(world: World, legacy: QuizAttempt) -> int:
    """The ledger row the legacy attempt's own transaction wrote, at its instant."""
    gamification = GamificationService(world.rewards, clock=lambda: legacy.submitted_at)  # type: ignore[arg-type, return-value]
    rewards = await gamification.open(USER)
    await gamification.award_first(rewards, Activity.QUIZ, QUIZ_ID, correct=1)
    return (await gamification.close(rewards)).xp_awarded


async def test_a_stale_version_is_409_and_writes_nothing(world: World) -> None:
    with pytest.raises(AppError) as raised:
        await _submit(world, "key-00000001", _submission(version="0" * 64))

    assert raised.value.code is ErrorCode.CONFLICT_QUIZ_CHANGED
    assert (world.rewards.locks, world.records.rows, world.repo.attempts) == (0, {}, {})


async def test_a_question_added_after_grading_makes_the_submission_stale(world: World) -> None:
    """Row locks cannot stop an insert: the membership is read again under the lock."""
    world.repo.extra_member = True

    with pytest.raises(AppError) as raised:
        await _submit(world, "key-00000001", _submission())

    assert raised.value.code is ErrorCode.CONFLICT_QUIZ_CHANGED
    assert (world.records.rows, world.repo.attempts, world.session.commits) == ({}, {}, 0)


async def test_an_invalid_answer_set_is_400_and_leaves_the_key_free(world: World) -> None:
    body = {
        "version": _version(),
        "answers": [
            {"question_id": str(QUESTIONS[0].id), "option_ids": ["zz"]},
            {"question_id": str(uuid.uuid4()), "boolean": True},
        ],
    }

    with pytest.raises(AppError) as raised:
        await _submit(world, "key-00000001", QuizSubmission.model_validate(body))

    assert raised.value.code is ErrorCode.VALIDATION_FAILED
    assert [(d.field, d.issue) for d in raised.value.details] == [
        ("answers.0.option_ids", "names an option this question lacks"),
        ("answers.1.question_id", "is not in this quiz"),
        ("answers", "must answer every question"),
    ]
    assert (await _submit(world, "key-00000001", _submission())).created


async def test_a_twin_that_committed_during_the_lock_wait_is_a_repeat(world: World) -> None:
    first = (await _submit(world, "key-00000001", _submission())).result
    world.cache.lost()
    real, looked = world.records.find, {"n": 0}

    async def committed_meanwhile(*args: Any) -> Any:
        looked["n"] += 1
        return None if looked["n"] == 1 else await real(*args)

    world.records.find = committed_meanwhile  # type: ignore[method-assign, assignment]
    real_by_key = world.repo.attempt_by_key
    by_key = {"n": 0}

    async def unseen_first(*args: Any) -> Any:
        by_key["n"] += 1
        return None if by_key["n"] == 1 else await real_by_key(*args)

    world.repo.attempt_by_key = unseen_first  # type: ignore[method-assign, assignment]

    again = await _submit(world, "key-00000001", _submission())

    assert not again.created and again.result == first
    assert world.session.commits == 1


async def test_unlimited_retakes_earn_one_repeat_award_per_quiz_per_day(world: World) -> None:
    await _submit(world, "key-00000001", _submission())
    retakes = [
        (await _submit(world, f"key-retake-{n:04d}", _submission())).result for n in range(8)
    ]

    assert [r.xp_awarded for r in retakes] == [REPEAT_AWARD[Activity.QUIZ]] + [0] * 7
    assert len(world.repo.attempts) == 9
    assert world.progress.items[(ContentType.QUIZ, QUIZ_ID)].score == Decimal("100.00")


async def test_a_malformed_stored_key_is_a_500_integrity_fault(world: World) -> None:
    broken = _question(3, QuestionType.MCQ, {"option_ids": ["q"]}, ["a"])  # key outside options
    world.repo.rows = [broken]
    body = {
        "version": scoring.version(QUIZ_ID, UPDATED, [(broken.id, UPDATED)]),
        "answers": [{"question_id": str(broken.id), "option_ids": ["a"]}],
    }

    with pytest.raises(AppError) as raised:
        await _submit(world, "key-00000001", QuizSubmission.model_validate(body))

    assert raised.value.code is ErrorCode.INTERNAL_ERROR
