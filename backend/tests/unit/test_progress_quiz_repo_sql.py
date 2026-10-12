"""The SQL the progress, ledger and quiz repositories send — compiled, never executed.

Pins what the database guarantees rest on: the totals lock, the ``ON CONFLICT`` keys,
the forward-only merge, and that nothing served before submission selects an answer
key or explanation (REQ-QZ-001). Behaviour against PostgreSQL runs in ``tests/progress/``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.dialects import postgresql

from app.db.models.enums import ContentType, ProgressStatus
from app.domain.gamification.xp_table import Activity, first_award
from app.repositories.gamification_repo import GamificationRepository
from app.repositories.progress_repo import ItemState, ProgressRepository
from app.repositories.quiz_repo import QuizRepository

USER = uuid.UUID(int=1)
AT = datetime(2026, 10, 12, tzinfo=UTC)


class _Result:
    def __init__(self, row: tuple[Any, ...]) -> None:
        self._row = row

    def one(self) -> tuple[Any, ...]:
        return self._row

    def one_or_none(self) -> None:
        return None

    def scalar_one_or_none(self) -> None:
        return None

    def all(self) -> list[Any]:
        return []


class _Session:
    """Records each statement compiled for PostgreSQL; answers with ``row``."""

    def __init__(self, row: tuple[Any, ...] = ()) -> None:
        self.sql: list[str] = []
        self.row = row

    def _record(self, statement: Any) -> None:
        dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
        self.sql.append(" ".join(str(statement.compile(dialect=dialect)).split()))

    async def execute(self, statement: Any, *_: Any) -> _Result:
        self._record(statement)
        return _Result(self.row)

    async def scalar(self, statement: Any) -> int:
        self._record(statement)
        return 0

    async def scalars(self, statement: Any) -> _Result:
        self._record(statement)
        return _Result(())


async def test_the_totals_row_is_created_then_locked_for_update() -> None:
    session = _Session(row=(uuid.uuid4(), 0, 0, None, 0))

    await GamificationRepository(session).lock_totals(USER)  # type: ignore[arg-type]

    create, lock = session.sql
    assert create.startswith("INSERT INTO user_progress")
    assert create.endswith("ON CONFLICT (user_id) DO NOTHING")
    assert lock.endswith("FOR UPDATE OF user_progress")
    assert 'JOIN "user"' in lock  # the offset, read with the lock in one statement


async def test_an_award_is_inserted_at_most_once_per_ledger_key() -> None:
    session = _Session()

    stored = await GamificationRepository(session).insert_award(  # type: ignore[arg-type]
        USER, first_award(Activity.ARTICLE, uuid.uuid4()), key="k", at=AT
    )

    assert stored is False  # nothing returned: the key was already there
    (sql,) = session.sql
    assert "ON CONFLICT (user_id, idempotency_key) DO NOTHING RETURNING xp_event.id" in sql


async def test_a_progress_row_is_read_for_update() -> None:
    session = _Session()

    await ProgressRepository(session).find_item(USER, ContentType.ARTICLE, uuid.uuid4())  # type: ignore[arg-type]

    assert session.sql[0].endswith("FOR UPDATE")


async def test_the_merge_only_moves_a_row_forward() -> None:
    session = _Session(row=(ProgressStatus.COMPLETED, None, AT))
    state = ItemState(ProgressStatus.IN_PROGRESS, Decimal("50.00"), None)

    await ProgressRepository(session).merge_item(  # type: ignore[arg-type]
        USER, ContentType.QUIZ, uuid.uuid4(), state, at=AT
    )

    (sql,) = session.sql
    assert "ON CONFLICT (user_id, content_type, content_id) DO UPDATE SET" in sql
    assert "status = greatest(progress_item.status, excluded.status)" in sql
    assert "score = greatest(progress_item.score, excluded.score)" in sql
    assert "completed_at = coalesce(progress_item.completed_at, excluded.completed_at)" in sql


async def test_questions_served_before_submission_select_no_answer_or_explanation() -> None:
    session = _Session()
    repo = QuizRepository(session)  # type: ignore[arg-type]

    await repo.questions(uuid.uuid4())
    await repo.page(offset=0, limit=20)
    await repo.find(uuid.uuid4())

    for sql in session.sql:
        assert "correct_answer" not in sql.split(" FROM ")[0]
        assert "explanation" not in sql.split(" FROM ")[0]


async def test_only_published_quizzes_with_verified_gradable_questions_are_served() -> None:
    session = _Session()

    await QuizRepository(session).count()  # type: ignore[arg-type]

    (sql,) = session.sql
    assert "quiz.status = %(status_1)s" in sql
    assert "EXISTS (SELECT * FROM question" in sql
    assert "NOT (EXISTS (SELECT * FROM question" in sql
    assert "question.question_type IN" in sql
    assert "question.question_type NOT IN" in sql


async def test_an_attempt_is_inserted_at_most_once_per_key() -> None:
    session = _Session()

    attempt_id = await QuizRepository(session).insert_attempt(  # type: ignore[arg-type]
        user_id=USER,
        quiz_id=uuid.uuid4(),
        key="key-00000001",
        score=Decimal("50.00"),
        total=2,
        correct=1,
        quiz_version="0" * 64,
        at=AT,
    )

    assert attempt_id is None
    (sql,) = session.sql
    assert "ON CONFLICT (user_id, idempotency_key) DO NOTHING RETURNING quiz_attempt.id" in sql


async def test_grading_reads_hold_the_quiz_and_its_questions_for_share() -> None:
    session = _Session()
    repo = QuizRepository(session)  # type: ignore[arg-type]

    await repo.find(uuid.uuid4(), share_lock=True)
    await repo.keyed_questions(uuid.uuid4())
    await repo.find(uuid.uuid4())

    locked_quiz, locked_questions, plain = session.sql
    assert locked_quiz.endswith("FOR SHARE OF quiz")
    assert locked_questions.endswith("FOR SHARE")
    assert "FOR SHARE" not in plain  # reads before submission take no lock


async def test_the_repeat_cap_counts_every_later_repeat_row() -> None:
    session = _Session()

    await GamificationRepository(session).repeat_xp_since(USER, AT)  # type: ignore[arg-type]

    (sql,) = session.sql
    assert "xp_event.created_at > %(created_at_1)s" in sql
    assert "xp_event.created_at <" not in sql  # a row stamped slightly ahead still counts


async def test_a_replay_reads_only_the_attempt_s_own_answer_rows() -> None:
    """Spec v3.4: no current question content is selected for a replay; the question
    is joined for its never-updated ``created_at`` and ``id`` order only."""
    session = _Session()

    await QuizRepository(session).answers(uuid.uuid4())  # type: ignore[arg-type]

    (sql,) = session.sql
    selected = sql.split(" FROM ")[0]
    assert "answer.correct_answer_snapshot" in selected and "answer.given_answer" in selected
    assert "question." not in selected
    assert sql.endswith("ORDER BY question.created_at, question.id")


async def test_the_membership_check_reads_fresh_without_a_lock() -> None:
    session = _Session()

    await QuizRepository(session).served_membership(uuid.uuid4())  # type: ignore[arg-type]

    (sql,) = session.sql
    assert "FOR SHARE" not in sql and "FOR UPDATE" not in sql
    assert "question.verification_status" in sql
