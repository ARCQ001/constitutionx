"""The quiz candidate file (REQ-QZ-001/004/006; ADR 0014; ADR 0012 A1).

``docs/content-review/demo_quiz_candidates.jsonl`` holds one candidate question per line,
drafted for the Content Reviewer and never approved by being here. This module reads it
strictly and checks it against the committed Part III extraction, with no database:

- every line is one record with exactly the expected fields (no extra, none missing);
- ``review_sha256`` is the SHA-256 of the record's canonical JSON without that field
  (keys sorted, ``,``/``:`` separators, UTF-8): a decision binds to it;
- only gradable types (``mcq``, ``scenario``, ``true_false``); an option question has two
  or more options with distinct ids and **exactly one** correct option (REQ-QZ-004); a
  ``true_false`` question has no options and a boolean key;
- ``verification_status`` is ``draft``: a candidate never claims a review;
- the reference is an Article of the approved source whose number, title, pages and
  text fingerprint are exactly the committed Part III record's;
- candidate keys are unique; prompts are distinct within the file (no near-duplicate by
  normalised text); each quiz key names one title and topic, and titles are unique, so a
  stored quiz is identified by its source and title (the schema has no external key).

A quiz's ``membership_sha256`` fingerprints its title, topic and the ordered list of its
candidates' keys and fingerprints: a publication decision binds to it, so adding, removing
or changing a question makes the decision stale.

Reports name candidates by key, never by content.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    ValidationError,
)

from scripts.part_iii.artifact import Artifact
from scripts.part_iii.source import EXPECTED_SHA256

#: The prepared review package; ``--candidates`` reads another file.
CANDIDATES_PATH = (
    Path(__file__).resolve().parents[3] / "docs" / "content-review" / ("demo_quiz_candidates.jsonl")
)

Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Hex64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
Short = Annotated[str, StringConstraints(min_length=1, max_length=200)]
OPTION_TYPES = frozenset({"mcq", "scenario"})
BOOLEAN_TYPES = frozenset({"true_false"})


class CandidateError(Exception):
    """The candidate file cannot be used; nothing is loaded or applied."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


class Option(_Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{1,8}$")]
    text: Text


class Options(_Strict):
    options: Annotated[list[Option], Field(min_length=2, max_length=8)]


class OptionKey(_Strict):
    option_ids: Annotated[list[str], Field(min_length=1)]


class BooleanKey(_Strict):
    boolean: StrictBool


class Reference(_Strict):
    type: Literal["article"]
    article_number: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,3}[A-Z]{0,2}$")]
    article_title: Short
    printed_page: StrictInt
    pdf_page: StrictInt
    source_sha256: Hex64
    article_text_sha256: Hex64


class Candidate(_Strict):
    candidate_key: Key
    quiz_key: Key
    quiz_title: Short
    quiz_topic: Short
    question_type: Literal["mcq", "scenario", "true_false"]
    prompt: Text
    options: Options | None
    correct_answer: OptionKey | BooleanKey
    explanation: Text
    difficulty: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    origin: Literal["human", "ai_generated"]
    verification_status: Literal["draft"]
    reference: Reference
    review_sha256: Hex64

    def body(self) -> dict[str, object]:
        """The record as fingerprinted: everything but ``review_sha256``."""
        return self.model_dump(mode="json", exclude={"review_sha256"})

    def fingerprint(self) -> str:
        return fingerprint(self.body())

    @property
    def options_json(self) -> dict[str, object] | None:
        return None if self.options is None else self.options.model_dump(mode="json")

    @property
    def key_json(self) -> dict[str, object]:
        return self.correct_answer.model_dump(mode="json")


def fingerprint(body: dict[str, object]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CandidateQuiz:
    key: str
    title: str
    topic: str
    questions: tuple[Candidate, ...]

    @property
    def membership_sha256(self) -> str:
        return fingerprint(
            {
                "quiz_key": self.key,
                "title": self.title,
                "topic": self.topic,
                "questions": [[q.candidate_key, q.review_sha256] for q in self.questions],
            }
        )


@dataclass(frozen=True, slots=True)
class CandidateSet:
    candidates: tuple[Candidate, ...]
    file_sha256: str

    def by_key(self) -> dict[str, Candidate]:
        return {c.candidate_key: c for c in self.candidates}

    def quizzes(self) -> tuple[CandidateQuiz, ...]:
        """In file order of first appearance; questions in file order."""
        order: list[str] = []
        grouped: dict[str, list[Candidate]] = {}
        for candidate in self.candidates:
            if candidate.quiz_key not in grouped:
                order.append(candidate.quiz_key)
            grouped.setdefault(candidate.quiz_key, []).append(candidate)
        return tuple(
            CandidateQuiz(
                key, grouped[key][0].quiz_title, grouped[key][0].quiz_topic, tuple(grouped[key])
            )
            for key in order
        )

    def quiz(self, key: str) -> CandidateQuiz | None:
        return next((quiz for quiz in self.quizzes() if quiz.key == key), None)


def _normalised(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _key_problems(candidate: Candidate) -> list[str]:
    """The options and the key: supported shape, exactly one correct option (REQ-QZ-004)."""
    where = candidate.candidate_key
    problems: list[str] = []
    key = candidate.correct_answer
    if candidate.question_type in OPTION_TYPES:
        ids = [] if candidate.options is None else [o.id for o in candidate.options.options]
        if candidate.options is None:
            problems.append(f"{where}: an option question needs options")
        elif len(set(ids)) != len(ids):
            problems.append(f"{where}: option ids repeat")
        if not isinstance(key, OptionKey):
            problems.append(f"{where}: an option question needs an option_ids key")
        elif len(key.option_ids) != 1 or key.option_ids[0] not in ids:
            problems.append(f"{where}: exactly one correct option, one of its own (REQ-QZ-004)")
    else:
        if candidate.options is not None:
            problems.append(f"{where}: a true_false question has no options")
        if not isinstance(key, BooleanKey):
            problems.append(f"{where}: a true_false question needs a boolean key")
    return problems


def _reference_problems(candidate: Candidate, part_iii: Artifact) -> list[str]:
    """The cited Article is the committed Part III record, of the approved source."""
    where = candidate.candidate_key
    problems: list[str] = []
    ref = candidate.reference
    article = part_iii.by_number().get(ref.article_number)
    if ref.source_sha256 != EXPECTED_SHA256 or part_iii.source_sha256 != EXPECTED_SHA256:
        problems.append(f"{where}: the reference is not to the approved source")
    if article is None or article.omitted:
        problems.append(f"{where}: Article {ref.article_number} is not a committed Part III record")
    elif (
        ref.article_title != article.title
        or ref.article_text_sha256 != article.text_sha256
        or ref.printed_page not in range(article.printed_pages[0], article.printed_pages[1] + 1)
        or ref.pdf_page not in range(article.pdf_pages[0], article.pdf_pages[1] + 1)
    ):
        problems.append(
            f"{where}: the reference does not match Article {ref.article_number}'s committed record"
        )
    return problems


def candidate_problems(candidate: Candidate, part_iii: Artifact) -> list[str]:
    """Why one parsed record cannot be used; none if it can."""
    problems: list[str] = []
    if candidate.review_sha256 != candidate.fingerprint():
        problems.append(f"{candidate.candidate_key}: review_sha256 is not the record's fingerprint")
    return problems + _key_problems(candidate) + _reference_problems(candidate, part_iii)


def set_problems(candidates: Sequence[Candidate], part_iii: Artifact) -> list[str]:
    """Every problem in the file, record by record and across records."""
    problems: list[str] = []
    keys: set[str] = set()
    prompts: dict[str, str] = {}
    quizzes: dict[str, tuple[str, str]] = {}
    titles: dict[str, str] = {}
    for candidate in candidates:
        problems += candidate_problems(candidate, part_iii)
        where = candidate.candidate_key
        if where in keys:
            problems.append(f"{where}: the candidate key repeats")
        keys.add(where)
        normal = _normalised(candidate.prompt)
        if normal in prompts:
            problems.append(f"{where}: the prompt duplicates {prompts[normal]}'s")
        prompts.setdefault(normal, where)
        identity = (candidate.quiz_title, candidate.quiz_topic)
        if quizzes.setdefault(candidate.quiz_key, identity) != identity:
            problems.append(f"{where}: quiz {candidate.quiz_key} has another title or topic")
        if titles.setdefault(candidate.quiz_title, candidate.quiz_key) != candidate.quiz_key:
            problems.append(f"{where}: two quiz keys share the title of {candidate.quiz_key}")
    if not candidates:
        problems.append("the candidate file holds no candidate")
    return problems


def read_candidates(part_iii: Artifact, path: Path = CANDIDATES_PATH) -> CandidateSet:
    """The checked candidate file, or ``CandidateError`` naming every problem."""
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise CandidateError("the candidate file cannot be read as UTF-8 text") from None
    candidates: list[Candidate] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise CandidateError(f"candidate line {number}: blank; every line is a candidate")
        try:
            candidates.append(Candidate.model_validate_json(line))
        except ValidationError as error:
            fields = sorted(
                {".".join(str(part) for part in item["loc"]) or "line" for item in error.errors()}
            )
            raise CandidateError(f"candidate line {number}: invalid {fields}") from None
    if problems := set_problems(candidates, part_iii):
        raise CandidateError("; ".join(problems))
    return CandidateSet(tuple(candidates), hashlib.sha256(raw).hexdigest())
