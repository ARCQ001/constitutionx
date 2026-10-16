"""Loading quiz candidates as drafts (REQ-QZ-001/004; ADR 0014's content-write convention).

Three parts, so every decision is testable without a database:

- ``read_quiz_snapshot`` (async, reads only) gathers what is stored. In a write run it
  locks, in this fixed order: the approved ``content_source`` row ``FOR UPDATE`` (two
  content writers cannot interleave), then every stored quiz the candidates name,
  ``FOR UPDATE`` in id order. Attempt grading holds a served quiz ``FOR SHARE`` to its
  commit (``QuizRepository.find(share_lock=True)``), so a writer waits for in-flight
  attempts, and always takes the quiz before its questions, as grading does;
- ``plan_quiz_load`` (pure) decides what to insert and every conflict;
- ``apply_quiz_load`` (async) inserts in the caller's transaction, refusing a plan with any
  conflict before writing anything.

The rules:

- The source must already be loaded by ``scripts.load_part_iii`` with its approved values,
  and every referenced Article loaded for it and identical to its committed record. Being
  ``verified`` is not needed to load a draft; approving a question needs it (``review``).
- A stored quiz is identified by its source and title; a question by its quiz and prompt
  (the schema has no external key). Two stored quizzes with one candidate title, or two
  questions with one prompt in a quiz, are conflicts.
- An absent quiz is inserted as ``draft`` with all its questions. An absent question of a
  stored **draft** quiz is inserted, and the quiz row is updated in the same transaction
  (ADR 0014). A published quiz never gains a question: that is a conflict.
- A stored question must be exactly its candidate: type, options, key, explanation,
  difficulty, origin, and its reference to the Article's row. A stored question the
  candidates do not hold, in a candidate quiz, is a conflict.
- Questions are inserted ``draft`` with no reviewer and no review time. Nothing is ever
  updated (beyond the parent quiz's ``updated_at``), deleted, reviewed, verified or
  published here.

Reports name quizzes and candidates by key, never by content.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.content import ContentSource
from app.db.models.enums import (
    ContentType,
    QuestionOrigin,
    QuestionType,
    QuizStatus,
    VerificationStatus,
)
from app.db.models.quiz import Question, Quiz
from app.schemas.jsonb.quiz import CorrectAnswer, QuestionOptions
from scripts.part_iii.artifact import Artifact
from scripts.part_iii.load import matches, source_conflicts, stored_articles
from scripts.part_iii.source import SOURCE_ROW
from scripts.quiz.candidates import Candidate, CandidateQuiz, CandidateSet


class QuizLoadError(Exception):
    """The candidates cannot be loaded; nothing is written."""


@dataclass(frozen=True, slots=True)
class StoredArticle:
    id: uuid.UUID
    matches: bool
    verified: bool
    superseded: bool


@dataclass(frozen=True, slots=True)
class StoredQuestion:
    id: uuid.UUID
    prompt: str | None
    question_type: str | None
    options: dict[str, object] | None
    correct_answer: dict[str, object] | None
    explanation: str
    difficulty: str | None
    origin: str | None
    reference_type: str | None
    reference_id: uuid.UUID | None
    status: str
    reviewer_id: uuid.UUID | None
    reviewed_at: object


@dataclass(frozen=True, slots=True)
class StoredQuiz:
    id: uuid.UUID
    title: str | None
    topic: str | None
    difficulty: str | None
    status: str | None
    questions: tuple[StoredQuestion, ...] = ()


@dataclass(frozen=True, slots=True)
class QuizSnapshot:
    source_id: uuid.UUID | None
    source_problems: tuple[str, ...] = ()
    #: Article number → its stored row, for the approved source.
    articles: Mapping[str, StoredArticle] = field(default_factory=dict)
    #: Candidate title → every stored quiz of the source with that title.
    quizzes: Mapping[str, tuple[StoredQuiz, ...]] = field(default_factory=dict)


@dataclass
class QuizLoadPlan:
    #: quiz key → candidate keys to insert; a key in ``new_quizzes`` inserts the quiz too.
    inserts: dict[str, list[str]] = field(default_factory=dict)
    new_quizzes: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    source_id: uuid.UUID | None = None

    @property
    def ok(self) -> bool:
        return not self.conflicts

    @property
    def question_inserts(self) -> int:
        return sum(len(keys) for keys in self.inserts.values())

    def report(self) -> str:
        lines = [
            f"quizzes to insert: {len(self.new_quizzes)}",
            f"questions to insert: {self.question_inserts}",
            f"questions already loaded: {len(self.unchanged)}",
            f"conflicts: {len(self.conflicts)}",
            *(f"  {conflict}" for conflict in self.conflicts),
        ]
        return "\n".join(lines) + "\n"


def expected_question(candidate: Candidate, article_id: uuid.UUID) -> dict[str, object]:
    """The stored shape of a candidate, as compared with a stored row."""
    return {
        "prompt": candidate.prompt,
        "question_type": candidate.question_type,
        "options": candidate.options_json,
        "correct_answer": candidate.key_json,
        "explanation": candidate.explanation,
        "difficulty": candidate.difficulty,
        "origin": candidate.origin,
        "reference_type": ContentType.ARTICLE.value,
        "reference_id": article_id,
    }


def _stored_shape(row: StoredQuestion) -> dict[str, object]:
    return {
        "prompt": row.prompt,
        "question_type": row.question_type,
        "options": row.options,
        "correct_answer": row.correct_answer,
        "explanation": row.explanation,
        "difficulty": row.difficulty,
        "origin": row.origin,
        "reference_type": row.reference_type,
        "reference_id": row.reference_id,
    }


def plan_quiz_load(snapshot: QuizSnapshot, candidates: CandidateSet) -> QuizLoadPlan:
    """What loading would do, decided from the snapshot alone (no database)."""
    plan = QuizLoadPlan(source_id=snapshot.source_id)
    if snapshot.source_id is None:
        plan.conflicts.append("the approved source is not loaded (run scripts.load_part_iii)")
        return plan
    plan.conflicts += [f"source: {problem}" for problem in snapshot.source_problems]
    for candidate in candidates.candidates:
        number = candidate.reference.article_number
        article = snapshot.articles.get(number)
        if article is None or not article.matches:
            plan.conflicts.append(
                f"{candidate.candidate_key}: Article {number} is not loaded as committed"
            )
    if plan.conflicts:
        return plan
    for quiz in candidates.quizzes():
        stored = snapshot.quizzes.get(quiz.title, ())
        if not stored:
            plan.new_quizzes.append(quiz.key)
            plan.inserts[quiz.key] = [q.candidate_key for q in quiz.questions]
        elif len(stored) > 1:
            plan.conflicts.append(f"{quiz.key}: {len(stored)} stored quizzes share its title")
        else:
            _plan_stored_quiz(plan, snapshot, quiz, stored[0])
    if plan.conflicts:
        plan.inserts.clear()
        plan.new_quizzes.clear()
    return plan


def _plan_stored_quiz(
    plan: QuizLoadPlan, snapshot: QuizSnapshot, quiz: CandidateQuiz, row: StoredQuiz
) -> None:
    """One candidate quiz already stored: what it lacks, and every way it differs."""
    if (row.topic, row.difficulty) != (quiz.topic, None):
        plan.conflicts.append(f"{quiz.key}: the stored quiz's topic or difficulty differs")
    by_prompt: dict[str | None, list[StoredQuestion]] = {}
    for question in row.questions:
        by_prompt.setdefault(question.prompt, []).append(question)
    wanted = {q.prompt for q in quiz.questions}
    if extra := [p for p in by_prompt if p not in wanted]:
        plan.conflicts.append(
            f"{quiz.key}: {len(extra)} stored question(s) are not candidates of this quiz"
        )
    missing: list[str] = []
    for candidate in quiz.questions:
        found = by_prompt.get(candidate.prompt, [])
        article = snapshot.articles[candidate.reference.article_number]
        if not found:
            missing.append(candidate.candidate_key)
        elif len(found) > 1:
            plan.conflicts.append(f"{candidate.candidate_key}: stored more than once")
        elif _stored_shape(found[0]) != expected_question(candidate, article.id):
            plan.conflicts.append(
                f"{candidate.candidate_key}: the stored question differs from the candidate"
            )
        else:
            plan.unchanged.append(candidate.candidate_key)
    if missing and row.status != QuizStatus.DRAFT.value:
        plan.conflicts.append(f"{quiz.key}: a {row.status} quiz cannot gain questions (ADR 0014)")
    elif missing:
        plan.inserts[quiz.key] = missing


# ------------------------------------------------------------------ the database parts


def _question(row: Question) -> StoredQuestion:
    return StoredQuestion(
        id=row.id,
        prompt=row.prompt,
        question_type=None if row.question_type is None else row.question_type.value,
        options=None if row.options is None else row.options.model_dump(mode="json"),
        correct_answer=row.correct_answer.model_dump(mode="json"),
        explanation=row.explanation,
        difficulty=row.difficulty,
        origin=None if row.origin is None else row.origin.value,
        reference_type=None if row.reference_type is None else row.reference_type.value,
        reference_id=row.reference_id,
        status=row.verification_status.value,
        reviewer_id=row.reviewer_id,
        reviewed_at=row.reviewed_at,
    )


async def read_quiz_snapshot(
    session: AsyncSession, part_iii: Artifact, candidates: CandidateSet, *, lock: bool
) -> QuizSnapshot:
    """Read everything the plans need; with ``lock``, the source row then the quizzes."""
    statement = select(ContentSource).where(
        ContentSource.document == SOURCE_ROW["document"],
        ContentSource.version == SOURCE_ROW["version"],
    )
    source = (
        await session.execute(statement.with_for_update() if lock else statement)
    ).scalar_one_or_none()
    if source is None:
        return QuizSnapshot(source_id=None)
    extracted = part_iii.by_number()
    articles = {
        number: StoredArticle(
            row.id,
            number in extracted and matches(row, extracted[number]),
            row.verification_status is VerificationStatus.VERIFIED,
            row.superseded_by_id is not None,
        )
        for number, row in (await stored_articles(session, source.id)).items()
    }
    titles = sorted({quiz.title for quiz in candidates.quizzes()})
    quiz_query = (
        select(Quiz).where(Quiz.source_id == source.id, Quiz.title.in_(titles)).order_by(Quiz.id)
    )
    if lock:
        quiz_query = quiz_query.with_for_update()
    quiz_rows = list((await session.execute(quiz_query)).scalars())
    questions: dict[uuid.UUID, list[StoredQuestion]] = {}
    if quiz_rows:
        rows = await session.execute(
            select(Question)
            .where(Question.quiz_id.in_([row.id for row in quiz_rows]))
            .order_by(Question.id)
        )
        for question_row in rows.scalars():
            questions.setdefault(question_row.quiz_id, []).append(_question(question_row))
    by_title: dict[str, list[StoredQuiz]] = {}
    for quiz_row in quiz_rows:
        by_title.setdefault(quiz_row.title or "", []).append(
            StoredQuiz(
                quiz_row.id,
                quiz_row.title,
                quiz_row.topic,
                quiz_row.difficulty,
                None if quiz_row.status is None else quiz_row.status.value,
                tuple(questions.get(quiz_row.id, ())),
            )
        )
    return QuizSnapshot(
        source_id=source.id,
        source_problems=tuple(source_conflicts(source)),
        articles=articles,
        quizzes={title: tuple(found) for title, found in by_title.items()},
    )


async def touch_quiz(session: AsyncSession, quiz_id: uuid.UUID) -> None:
    """ADR 0014: a change to a quiz's membership or served questions updates the quiz row.

    ``clock_timestamp()``, not ``now()``: within one transaction ``now()`` is fixed, and the
    quiz's version (``scoring.version``) must change whenever its served set does.
    """
    quiz = await session.get_one(Quiz, quiz_id)
    quiz.updated_at = func.clock_timestamp()


async def apply_quiz_load(
    session: AsyncSession,
    candidates: CandidateSet,
    snapshot: QuizSnapshot,
    plan: QuizLoadPlan,
) -> tuple[int, int]:
    """Carry out ``plan`` in the caller's transaction; (quizzes, questions) inserted."""
    if not plan.ok or plan.source_id is None:
        raise QuizLoadError(plan.report())
    by_key = candidates.by_key()
    quizzes = questions = 0
    for quiz in candidates.quizzes():
        keys = plan.inserts.get(quiz.key, [])
        if not keys:
            continue
        if quiz.key in plan.new_quizzes:
            row = Quiz(
                title=quiz.title,
                topic=quiz.topic,
                difficulty=None,
                source_id=plan.source_id,
                status=QuizStatus.DRAFT,
            )
            session.add(row)
            await session.flush()
            quiz_id = row.id
            quizzes += 1
        else:
            quiz_id = snapshot.quizzes[quiz.title][0].id
            await touch_quiz(session, quiz_id)
        for key in keys:
            candidate = by_key[key]
            article = snapshot.articles[candidate.reference.article_number]
            session.add(
                Question(
                    quiz_id=quiz_id,
                    question_type=QuestionType(candidate.question_type),
                    prompt=candidate.prompt,
                    options=None
                    if candidate.options_json is None
                    else QuestionOptions.model_validate(candidate.options_json),
                    correct_answer=CorrectAnswer.model_validate(candidate.key_json),
                    explanation=candidate.explanation,
                    difficulty=candidate.difficulty,
                    reference_type=ContentType.ARTICLE,
                    reference_id=article.id,
                    origin=QuestionOrigin(candidate.origin),
                    verification_status=VerificationStatus.DRAFT,
                    reviewer_id=None,
                    reviewed_at=None,
                )
            )
            questions += 1
        await session.flush()
    return quizzes, questions


def stored_questions_by_key(
    snapshot: QuizSnapshot, candidates: CandidateSet
) -> dict[str, tuple[StoredQuiz, StoredQuestion]]:
    """Each loaded candidate's stored quiz and question (only unambiguous matches)."""
    found: dict[str, tuple[StoredQuiz, StoredQuestion]] = {}
    for quiz in candidates.quizzes():
        stored = snapshot.quizzes.get(quiz.title, ())
        if len(stored) != 1:
            continue
        for candidate in quiz.questions:
            rows = [q for q in stored[0].questions if q.prompt == candidate.prompt]
            if len(rows) == 1:
                found[candidate.candidate_key] = (stored[0], rows[0])
    return found
