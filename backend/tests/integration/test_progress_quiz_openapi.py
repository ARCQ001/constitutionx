"""Progress, gamification and quiz routes in the OpenAPI document — REQ-QZ-001; Phase 2
evidence, observation 6 (no advertised 422). No database."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

EVENTS = "/api/v1/progress/events"
PROGRESS = "/api/v1/progress"
SUMMARY = "/api/v1/gamification/summary"
QUIZZES = "/api/v1/quizzes"
QUIZ = "/api/v1/quizzes/{id}"
ATTEMPTS = "/api/v1/quizzes/{id}/attempts"
READ = {"200", "400", "401", "429", "503", "default"}
WRITE = {"200", "400", "401", "404", "409", "429", "503", "default"}


async def _document(client: AsyncClient) -> dict[str, Any]:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    document: dict[str, Any] = response.json()
    return document


async def test_every_route_documents_its_errors_and_no_422(client: AsyncClient) -> None:
    paths = (await _document(client))["paths"]

    assert set(paths[EVENTS]["post"]["responses"]) == WRITE
    assert set(paths[PROGRESS]["get"]["responses"]) == READ
    assert set(paths[SUMMARY]["get"]["responses"]) == READ
    assert set(paths[QUIZZES]["get"]["responses"]) == READ
    assert set(paths[QUIZ]["get"]["responses"]) == READ | {"404"}
    assert set(paths[ATTEMPTS]["post"]["responses"]) == WRITE | {"201"}


async def test_the_writes_document_the_idempotency_key_header(client: AsyncClient) -> None:
    paths = (await _document(client))["paths"]

    for operation in (paths[EVENTS]["post"], paths[ATTEMPTS]["post"]):
        (header,) = [p for p in operation["parameters"] if p["in"] == "header"]
        assert header["name"] == "Idempotency-Key"
        assert header["required"] is True
        assert header["schema"]["pattern"] == "^[A-Za-z0-9._:-]{8,128}$"


async def test_the_progress_list_documents_its_one_filter(client: AsyncClient) -> None:
    operation = (await _document(client))["paths"][PROGRESS]["get"]

    names = {p["name"] for p in operation["parameters"] if p["in"] == "query"}

    assert names == {"page", "page_size", "content_type"}


async def test_nothing_served_before_submission_can_carry_an_answer(client: AsyncClient) -> None:
    """REQ-QZ-001: the pre-submission models have no answer-key or explanation field."""
    schemas = (await _document(client))["components"]["schemas"]

    assert set(schemas["QuizQuestion"]["properties"]) == {
        "id",
        "question_type",
        "prompt",
        "options",
        "difficulty",
    }
    assert set(schemas["QuizDetail"]["properties"]) == {
        "id",
        "title",
        "topic",
        "difficulty",
        "version",
        "source",
        "questions",
    }
    assert set(schemas["QuizListItem"]["properties"]) == {
        "id",
        "title",
        "topic",
        "difficulty",
        "question_count",
    }
    assert set(schemas["QuestionOption"]["properties"]) == {"id", "text"}


async def test_no_request_model_accepts_a_score_xp_or_user(client: AsyncClient) -> None:
    schemas = (await _document(client))["components"]["schemas"]

    event = set(schemas["ProgressEventRequest"]["properties"])
    submission = set(schemas["QuizSubmission"]["properties"])
    choice = set(schemas["ChoiceIn"]["properties"])

    assert event == {
        "event_id",
        "event_type",
        "module",
        "content_type",
        "content_id",
        "occurred_at",
        "properties",
    }
    assert submission == {"version", "answers"}
    assert choice == {"question_id", "option_ids", "boolean"}


async def test_the_summary_has_no_invented_level(client: AsyncClient) -> None:
    schemas = (await _document(client))["components"]["schemas"]

    assert set(schemas["GamificationSummary"]["properties"]) == {
        "xp_total",
        "streak_days",
        "last_activity_date",
    }
