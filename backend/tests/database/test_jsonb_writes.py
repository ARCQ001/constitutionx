"""JSONB validation on write, against PostgreSQL — REQ-JSN-001, REQ-JSN-002;
spec v3.4 ``GivenAnswer`` for ``answer.given_answer`` (resolving ADR 0010 C3 for gradable types).
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import StatementError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.identity import Achievement, User
from app.db.models.quiz import Answer, QuizAttempt
from app.db.models.scenario import ScenarioSession
from app.schemas.jsonb.gamification import AchievementCriteria
from app.schemas.jsonb.quiz import CorrectAnswer, GivenAnswer
from app.schemas.jsonb.scenario import Fact, ScenarioOption, ScenarioResult
from tests.database import factories

CRITERIA = {"type": "streak", "metric": "days", "threshold": 7, "scope": None}


async def _refused_write(session: AsyncSession, row: object) -> BaseException:
    with pytest.raises(StatementError) as excinfo:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    return excinfo.value.orig  # type: ignore[return-value]


async def _stored(session: AsyncSession, row_id: object) -> Any:
    query = select(type_coerce(Achievement.criteria, JSONB)).where(Achievement.id == row_id)
    return (await session.execute(query)).scalar_one()


async def test_a_valid_value_round_trips_as_its_model(session: AsyncSession) -> None:
    row = await factories.add(
        session, Achievement(code=factories.unique("fixture"), criteria=CRITERIA)
    )
    row_id = row.id
    await session.refresh(row)  # re-read from PostgreSQL through the column type

    assert await _stored(session, row_id) == CRITERIA
    assert row.criteria == AchievementCriteria(
        type="streak", metric="days", threshold=7, scope=None
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {**CRITERIA, "threshold": "7"},  # string for int: never coerced (REQ-JSN-002)
        {**CRITERIA, "type": "total"},  # outside the §11 set
        {**CRITERIA, "extra": 1},  # unknown key
        {k: v for k, v in CRITERIA.items() if k != "scope"},  # missing key
    ],
)
async def test_an_invalid_value_raises_and_nothing_is_stored(
    session: AsyncSession, invalid: dict[str, Any]
) -> None:
    code = factories.unique("fixture")

    error = await _refused_write(session, Achievement(code=code, criteria=invalid))

    assert isinstance(error, ValidationError)
    stored = select(func.count()).select_from(Achievement).where(Achievement.code == code)
    assert (await session.execute(stored)).scalar_one() == 0


async def test_none_is_stored_as_sql_null(session: AsyncSession) -> None:
    row = await factories.add(session, Achievement(code=factories.unique("fixture"), criteria=None))

    is_null = select(Achievement.criteria.is_(None)).where(Achievement.id == row.id)
    assert (await session.execute(is_null)).scalar_one() is True


async def test_a_nested_engine_result_round_trips(session: AsyncSession) -> None:
    """The deepest §11 shape: ScenarioResult with facts, options and citations."""
    user = await factories.user(session)
    content = await factories.source(session)
    result = ScenarioResult(
        situation_summary="s",
        facts=[Fact(key="k", value=None, state="unknown", evidence_span=None)],
        identified_issues=[],
        applicable_provisions=[],
        options=[
            ScenarioOption(
                title="t",
                description="d",
                status="unknown",
                preconditions=[],
                rule_id=None,
                citations=[factories.citation(content.id)],
            )
        ],
        clarifying_questions=["q"],
        fact_dependencies=[],
        uncertainty_notes=[],
        disclaimer="d",
    )
    row = await factories.add(session, ScenarioSession(user_id=user.id, result=result))
    await session.refresh(row)  # re-read from PostgreSQL through the column type

    assert row.result == result


async def test_given_answer_refuses_a_value_outside_its_contract(session: AsyncSession) -> None:
    """Spec v3.4 ``GivenAnswer`` (resolving C3 for gradable types): option ids or a
    boolean, canonical; ``pairs``, unknown keys and unsorted ids are refused."""
    user = await factories.user(session)
    quiz, question = await factories.quiz_with_question(session)
    attempt = await factories.add(
        session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k")
    )

    invalids: list[dict[str, Any]] = [
        {"pairs": [{"left": "a", "right": "b"}]},
        {"option_ids": ["b", "a"]},
        {"option_ids": []},
        {"boolean": "true"},
        {"any": "value"},
    ]
    for invalid in invalids:
        error = await _refused_write(
            session, Answer(attempt_id=attempt.id, question_id=question.id, given_answer=invalid)
        )
        assert isinstance(error, ValidationError), invalid


async def test_given_answer_and_snapshot_round_trip(session: AsyncSession) -> None:
    user = await factories.user(session)
    quiz, question = await factories.quiz_with_question(session)
    attempt = await factories.add(
        session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k")
    )
    given = GivenAnswer.model_validate({"option_ids": ["a", "b"]})
    key = CorrectAnswer.model_validate({"option_ids": ["b"]})

    answer = await factories.add(
        session,
        Answer(
            attempt_id=attempt.id,
            question_id=question.id,
            given_answer=given,
            correct_answer_snapshot=key,
            explanation_snapshot="Fixture explanation",
        ),
    )
    await session.refresh(answer)  # re-read through the column types

    assert (answer.given_answer, answer.correct_answer_snapshot) == (given, key)


async def test_given_answer_may_be_null(session: AsyncSession) -> None:
    user = await factories.user(session)
    quiz, question = await factories.quiz_with_question(session)
    attempt = await factories.add(
        session, QuizAttempt(user_id=user.id, quiz_id=quiz.id, idempotency_key="k")
    )

    answer = await factories.add(session, Answer(attempt_id=attempt.id, question_id=question.id))

    assert answer.given_answer is None


async def test_a_bad_value_never_reaches_the_user_table(session: AsyncSession) -> None:
    """A failed JSONB write inside a flush leaves the other rows of the flush usable."""
    user = await factories.user(session)
    await _refused_write(
        session, Achievement(code=factories.unique("fixture"), criteria={"type": "nope"})
    )

    assert await session.get(User, user.id) is not None
