"""Validate the quiz candidates and review ledger without a database (for a later CI step).

Run from ``backend/``::

    python -m scripts.validate_quiz_candidates
    python -m scripts.validate_quiz_candidates --fingerprints   # also the values to bind to

Checks the committed Part III extraction, the candidate file (schema, fingerprints,
supported types, one correct option, references to committed Articles, no duplicate
prompts) and, if present, the quiz review ledger against it (stale decisions, approvals
without every check, sequence, publication before every question is approved). Prints
counts and problems by key, never content; ``--fingerprints`` adds each quiz's
``membership_sha256`` and each candidate's ``review_sha256`` (the values a ledger decision
binds to). Exit status: 0 valid; 1 a problem.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from scripts.part_iii.artifact import ArtifactError, read_artifact
from scripts.quiz.candidates import CandidateError, read_candidates
from scripts.quiz.ledger import QuizLedgerError, ledger_problems, read_quiz_ledger


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    fingerprints = "--fingerprints" in (sys.argv[1:] if argv is None else argv)
    try:
        candidates = read_candidates(read_artifact())
        entries = read_quiz_ledger()
    except (ArtifactError, CandidateError, QuizLedgerError) as error:
        sys.stdout.write(f"Problem: {error}\n")
        return 1
    problems = ledger_problems(entries, candidates, clock())
    sys.stdout.write(
        f"quiz candidates: {len(candidates.candidates)} in {len(candidates.quizzes())} quizzes; "
        f"ledger decisions: {len(entries)}; problems: {len(problems)}\n"
    )
    sys.stdout.writelines(f"  {problem}\n" for problem in problems)
    if fingerprints:
        for quiz in candidates.quizzes():
            sys.stdout.write(f"quiz {quiz.key} membership_sha256 {quiz.membership_sha256}\n")
            sys.stdout.writelines(
                f"  question {q.candidate_key} review_sha256 {q.review_sha256}\n"
                for q in quiz.questions
            )
    if problems:
        return 1
    sys.stdout.write("OK: quiz candidates and ledger valid\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
