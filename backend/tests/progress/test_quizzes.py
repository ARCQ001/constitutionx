"""Quiz endpoints against the real database and Redis — §22, REQ-QZ-001, REQ-QZ-003,
REQ-QZ-005, REQ-XP-005, REQ-XP-006, REQ-PERF-004."""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select

from app.db.models.enums import QuestionType, QuizStatus, VerificationStatus
from app.db.models.identity import RequestIdempotency
from app.db.models.quiz import Answer, QuizAttempt
from app.domain.gamification.xp_table import (
    FIRST_AWARD,
    QUIZ_CORRECT_ANSWER_BONUS,
    REPEAT_AWARD,
    Activity,
)
from app.repositories.quiz_repo import QuizRepository
from app.schemas.jsonb.quiz import CorrectAnswer, GivenAnswer
from tests.articles.conftest import auth, statements
from tests.auth.conftest import SignedIn, execute, sign_in
from tests.progress.conftest import (
    QUIZZES,
    Quizzes,
    all_right,
    assert_reconciled,
    detail,
    items,
    key,
    ledger,
    submit,
)

HIDDEN = "Fixture explanation that must stay hidden"
WAIT_S = 30  # bounds every wait: a failure is reported, never a hang


async def _attempts(database: SecretStr, user_id: uuid.UUID) -> list[dict[str, object]]:
    return await execute(
        database, select(QuizAttempt.__table__).where(QuizAttempt.user_id == user_id)
    )


async def _quiz(quizzes: Quizzes, *kinds: QuestionType) -> uuid.UUID:
    quiz_id = await quizzes.quiz()
    for kind in kinds or (QuestionType.MCQ, QuestionType.TRUE_FALSE):
        await quizzes.question(quiz_id, kind)
    return quiz_id


# ------------------------------------------------------------------ reads


async def test_only_served_quizzes_are_listed_with_served_question_counts(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    served = await _quiz(quizzes, QuestionType.MCQ, QuestionType.SCENARIO)
    await quizzes.question(served, status=VerificationStatus.DRAFT)  # not counted
    for status in (QuizStatus.DRAFT, QuizStatus.REVIEW):
        await quizzes.question(await quizzes.quiz(status=status))
    unreviewed = await quizzes.quiz("Fixture unreviewed")
    await quizzes.question(unreviewed, status=VerificationStatus.IN_REVIEW)
    ungradable = await quizzes.quiz("Fixture ungradable")
    await quizzes.question(ungradable)
    await quizzes.question(
        ungradable, QuestionType.ARTICLE_MATCH, correct={"pairs": [{"left": "a", "right": "b"}]}
    )

    response = await client.get(QUIZZES, headers=auth(reader))

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert [(q["id"], q["question_count"]) for q in response.json()["data"]] == [(str(served), 2)]
    for hidden in (unreviewed, ungradable):
        assert (await client.get(f"{QUIZZES}/{hidden}", headers=auth(reader))).status_code == 404


@pytest.mark.parametrize("kind", [QuestionType.MCQ, QuestionType.SCENARIO, QuestionType.TRUE_FALSE])
async def test_no_question_type_reveals_its_answer_before_submission(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, kind: QuestionType
) -> None:
    """REQ-QZ-001, for every served type."""
    quiz_id = await _quiz(quizzes, kind)

    response = await client.get(f"{QUIZZES}/{quiz_id}", headers=auth(reader))
    listed = await client.get(QUIZZES, headers=auth(reader))

    for text in (response.text, listed.text):
        assert HIDDEN not in text
        assert "correct" not in text
        assert "explanation" not in text
        assert "is_correct" not in text
    (question,) = response.json()["data"]["questions"]
    assert set(question) == {"id", "question_type", "prompt", "options", "difficulty"}
    assert (question["options"] is None) is (kind is QuestionType.TRUE_FALSE)


async def test_an_absent_or_unpublished_quiz_is_the_same_404(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    draft = await quizzes.quiz(status=QuizStatus.DRAFT)
    await quizzes.question(draft)

    absent = await client.get(f"{QUIZZES}/{uuid.uuid4()}", headers=auth(reader))
    unpublished = await client.get(f"{QUIZZES}/{draft}", headers=auth(reader))

    for response in (absent, unpublished):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert "Fixture" not in response.text


async def test_reads_cost_the_same_statements_whatever_their_size(
    app: FastAPI, client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes, QuestionType.MCQ)
    with statements(app) as list_one:
        await client.get(QUIZZES, headers=auth(reader))
    with statements(app) as detail_one:
        await client.get(f"{QUIZZES}/{quiz_id}", headers=auth(reader))
    for _ in range(5):
        await _quiz(quizzes, QuestionType.MCQ)
        await quizzes.question(quiz_id, QuestionType.TRUE_FALSE)
    with statements(app) as list_many:
        await client.get(QUIZZES, headers=auth(reader))
    with statements(app) as detail_many:
        await client.get(f"{QUIZZES}/{quiz_id}", headers=auth(reader))

    assert len(list_many) == len(list_one)
    assert len(detail_many) == len(detail_one)


# ------------------------------------------------------------------ attempts


async def test_an_attempt_is_graded_on_the_server_and_recorded_atomically(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes)
    quiz = await detail(client, reader, quiz_id)
    body = all_right(quiz)
    body["answers"][1]["boolean"] = False  # the true_false question, wrong

    response = await submit(client, reader, quiz_id, body)

    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert (data["score"], data["correct"], data["total"]) == (50.0, 1, 2)
    assert data["xp_awarded"] == FIRST_AWARD[Activity.QUIZ] + QUIZ_CORRECT_ANSWER_BONUS
    assert [a["is_correct"] for a in data["answers"]] == [True, False]
    assert data["answers"][1]["correct_answer"] == {"boolean": True}  # now permitted
    assert data["answers"][1]["explanation"] == HIDDEN
    (attempt,) = await _attempts(quizzes.database, reader.user_id)
    assert attempt["idempotency_key"] and attempt["started_at"] is None
    answers = await execute(
        quizzes.database, select(Answer.__table__).where(Answer.attempt_id == attempt["id"])
    )
    assert sorted(a["is_correct"] for a in answers) == [False, True]
    assert attempt["quiz_version"] == quiz["version"]
    by_given = {str(a["question_id"]): a for a in answers}
    tf = by_given[data["answers"][1]["question_id"]]
    assert (tf["given_answer"], tf["correct_answer_snapshot"], tf["explanation_snapshot"]) == (
        GivenAnswer.model_validate({"boolean": False}),
        CorrectAnswer.model_validate({"boolean": True}),
        HIDDEN,
    )
    (record,) = await execute(
        quizzes.database,
        select(RequestIdempotency.__table__).where(RequestIdempotency.user_id == reader.user_id),
    )
    assert (record["quiz_attempt_id"], record["xp_awarded"]) == (attempt["id"], data["xp_awarded"])
    assert data["history_available"] is True
    (item,) = await items(quizzes.database, reader.user_id)
    assert (item["content_type"], item["status"], float(item["score"])) == (
        "quiz",
        "completed",
        50.0,
    )
    await assert_reconciled(quizzes.database, reader.user_id)


async def test_a_repeated_key_returns_the_original_result(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()
    first = await submit(client, reader, quiz_id, body, headers)

    again = await submit(client, reader, quiz_id, body, headers)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["data"] == first.json()["data"]
    assert again.json()["meta"] == {"replayed": True}
    assert len(await _attempts(quizzes.database, reader.user_id)) == 1
    assert len(await ledger(quizzes.database, reader.user_id)) == 1


async def test_a_key_reused_with_other_answers_or_another_quiz_is_409(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id, other_id = await _quiz(quizzes), await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()
    await submit(client, reader, quiz_id, body, headers)
    changed = {**body, "answers": [*body["answers"][:1], {**body["answers"][1], "boolean": False}]}

    other_answers = await submit(client, reader, quiz_id, changed, headers)
    other_quiz = await submit(
        client, reader, other_id, all_right(await detail(client, reader, other_id)), headers
    )

    for response in (other_answers, other_quiz):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONFLICT_IDEMPOTENCY_KEY_REUSED"
    assert len(await _attempts(quizzes.database, reader.user_id)) == 1


async def test_a_quiz_changed_since_it_was_read_is_409(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))
    await quizzes.question(quiz_id)  # a question added after the read

    response = await submit(client, reader, quiz_id, body)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_QUIZ_CHANGED"
    assert await _attempts(quizzes.database, reader.user_id) == []


async def test_answers_must_be_exactly_the_quiz_s_questions(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))
    cases = [
        {**body, "answers": body["answers"][:1]},  # one missing
        {**body, "answers": [*body["answers"], body["answers"][0]]},  # one twice
        {
            **body,
            "answers": [*body["answers"][:1], {"question_id": str(uuid.uuid4()), "boolean": True}],
        },
        {**body, "answers": [{**body["answers"][0], "option_ids": ["zz"]}, body["answers"][1]]},
    ]

    for case in cases:
        response = await submit(client, reader, quiz_id, case)
        assert response.status_code == 400, response.text
        assert all(d["field"].startswith("answers") for d in response.json()["error"]["details"])

    assert await _attempts(quizzes.database, reader.user_id) == []


async def test_a_retake_earns_the_reduced_award_and_keeps_the_best_score(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn
) -> None:
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))
    await submit(client, reader, quiz_id, body)
    worse = {**body, "answers": [*body["answers"][:1], {**body["answers"][1], "boolean": False}]}

    retake = await submit(client, reader, quiz_id, worse)

    assert retake.status_code == 201
    assert retake.json()["data"]["xp_awarded"] == REPEAT_AWARD[Activity.QUIZ]
    (item,) = await items(quizzes.database, reader.user_id)
    assert float(item["score"]) == 100.0
    assert len(await _attempts(quizzes.database, reader.user_id)) == 2
    await assert_reconciled(quizzes.database, reader.user_id)


async def test_attempts_and_keys_belong_to_their_user(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, database: SecretStr
) -> None:
    other = await sign_in(client, database, "other@example.org")
    quiz_id = await _quiz(quizzes)
    body, headers = all_right(await detail(client, reader, quiz_id)), key()

    mine = await submit(client, reader, quiz_id, body, headers)
    theirs = await submit(client, other, quiz_id, body, headers)  # the same key, another user

    assert (mine.status_code, theirs.status_code) == (201, 201)
    assert mine.json()["data"]["id"] != theirs.json()["data"]["id"]
    assert len(await _attempts(database, reader.user_id)) == 1
    assert len(await _attempts(database, other.user_id)) == 1


async def test_a_failure_mid_attempt_rolls_everything_back(
    client: AsyncClient, quizzes: Quizzes, reader: SignedIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    quiz_id = await _quiz(quizzes)
    body = all_right(await detail(client, reader, quiz_id))

    async def fail(*_: object, **__: object) -> None:
        raise RuntimeError("injected after the attempt insert")

    monkeypatch.setattr(QuizRepository, "insert_answers", fail)
    response = await submit(client, reader, quiz_id, body)

    assert response.status_code == 500
    assert "injected" not in response.text
    assert await _attempts(quizzes.database, reader.user_id) == []
    assert await ledger(quizzes.database, reader.user_id) == []
    assert await items(quizzes.database, reader.user_id) == []
