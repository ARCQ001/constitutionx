"""Record a decision the owner states in chat into the right review ledger — transcription only.

The owner decides; the agent transcribes. Every line carries the owner's own words in its
notes ("Recorded by the coding agent from the owner's chat message of <date>: "<quote>""),
the candidate's **current** fingerprint (computed here, never typed), and only the checks the
owner explicitly confirmed. An approval needs every check named with ``--confirmed``; the
tool never fills a check in. The line is validated with the ledger's own model and problem
rules before it is appended; anything wrong refuses and writes nothing.

    python -m scripts.record_owner_decision scenario scn-pm-first-weeks approved \\
        --reviewer yadavarcq@gmail.com --quote "approve the PM rules; all four checks done" \\
        --confirmed facts_neutral_and_complete rules_match_cited_clauses \\
                    citations_and_pages_correct nothing_reads_as_legal_advice

Kinds: ``part_v`` (key = Article number, or ``all``), ``role_play``, ``scenario``, ``lesson``,
``role_profile``, ``quiz_question`` (key = candidate key), ``learn_module`` (key = module order
index), ``constitution_text``, ``constitution_explanation``, ``constitution_layout`` (key = one
record key or several, comma-separated: ``preamble,part:I,article:1``). Writing a ledger changes no
database: applying it is the separate ``apply``/``deliver``/``review`` command.

``--standing-authorization`` (owner instruction of 1 Nov 2026, quoted in
``docs/content-review/owner-decisions.md``): for content the agent prepared within the agreed
scope, the line names the agent's own account as the preparer (``--reviewer``), records that
the automated source and functional checks passed, and says in its notes that the owner
authorized publication in advance and did not review the item personally. It never names the
owner as reviewer and never quotes the owner as approving the item.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from scripts.part_iii.source import EXPECTED_SHA256, LEARN_LEDGER_PATH

OWNER_EMAIL = "yadavarcq@gmail.com"
STANDING_AUTHORIZATION_DATE = "2026-11-01"


def _constitution_checks() -> dict[str, tuple[str, ...]]:
    from scripts.constitution.review import CHECKS as TARGETS

    return {f"constitution_{target}": names for target, names in TARGETS.items()}


CHECKS: dict[str, tuple[str, ...]] = {
    "part_v": ("matches_printed_text", "number_and_title_correct", "nothing_added_or_left_out"),
    "role_play": (
        "situations_fair_and_neutral",
        "outcomes_match_cited_clauses",
        "citations_and_pages_correct",
        "nothing_reads_as_legal_advice",
    ),
    "scenario": (
        "facts_neutral_and_complete",
        "rules_match_cited_clauses",
        "citations_and_pages_correct",
        "nothing_reads_as_legal_advice",
    ),
    "lesson": (
        "paraphrase_accurate_to_cited_clauses",
        "who_is_protected_stated_correctly",
        "quotes_citations_and_pages_correct",
        "plain_neutral_and_not_legal_advice",
        "meets_the_objective",
    ),
    "role_profile": (
        "items_match_cited_clauses",
        "power_holders_correct",
        "required_authorities_and_procedures_correct",
        "quotes_citations_and_pages_correct",
        "nothing_reads_as_legal_advice",
    ),
    "quiz_question": (
        "one_correct_answer_matches_source",
        "accurate_and_not_misleading",
        "citation_correct",
    ),
    "learn_module": (
        "title_matches_printed_heading",
        "order_matches_print",
        "articles_match_printed_list",
        "source_and_empty_text_confirmed",
    ),
    "amendment_act": (
        "text_matches_the_official_file",
        "sections_and_headings_correct",
        "provision_links_correct",
        "source_defects_disclosed",
    ),
    **_constitution_checks(),
}


class RefusedError(Exception):
    pass


Entries = tuple[list[BaseModel], Path, Any]


def _part_v(_kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.part_iii.ledger import Checks, LedgerEntry, ledger_problems
    from scripts.part_v.artifact import read_part_v_artifact
    from scripts.part_v.load import LEDGER_PATH

    art = read_part_v_artifact()
    numbers = [a.number for a in art.articles] if key == "all" else [key]
    by = art.by_number()
    if any(n not in by for n in numbers):
        raise RefusedError(f"no Part V Article {key} in the extraction")
    lines: list[BaseModel] = [
        LedgerEntry(
            article=n,
            text_sha256=by[n].text_sha256,
            printed_pages=by[n].printed_pages,
            checks=Checks(**checks),
            **base,
        )
        for n in numbers
    ]
    return lines, LEDGER_PATH, lambda es, now: ledger_problems(es, art, now)


def _candidate_kind(kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.part_v.artifact import whole_corpus

    corpus = whole_corpus()
    docs = Path(__file__).resolve().parents[2] / "docs" / "content-review"
    spec: dict[str, tuple[str, str, str, str, list[str]]] = {
        "role_play": (
            "scripts.role_play.ledger",
            "scripts.role_play.candidates",
            "read_candidates",
            "scenario_key",
            ["role_play_candidates.json", "role_play_pm_candidates.json", "role_play_batch_*"],
        ),
        "scenario": (
            "scripts.scenario.ledger",
            "scripts.scenario.candidates",
            "read_candidates",
            "scenario_key",
            ["scenario_candidates.json", "scenario_pm_candidates.json", "scenario_batch_*"],
        ),
        "lesson": (
            "scripts.learn_lesson.ledger",
            "scripts.learn_lesson.candidates",
            "read_lessons",
            "lesson_key",
            ["learn_lesson_candidates.json"],
        ),
    }
    ledger_name, candidates_name, reader, keyfield, files = spec[kind]
    lg: Any = importlib.import_module(ledger_name)
    module: Any = importlib.import_module(candidates_name)
    read: Any = getattr(module, reader)
    model: Any = lg.LessonDecision if kind == "lesson" else lg.ScenarioDecision
    # agent-prepared batches (1 Nov 2026) sit beside the original files, one file per batch
    paths = [
        p
        for name in files
        for p in sorted(docs.glob(f"{name}_candidates.json" if name.endswith("*") else name))
    ]
    sets = [read(corpus, path) for path in paths]
    # one ledger serves every candidate file of the kind, so it is checked against all of them
    every = (
        sets[0]
        if len(sets) == 1
        else module.CandidateSet(
            scenarios=tuple(c for s in sets for c in s.scenarios),
            file_sha256="+".join(s.file_sha256 for s in sets),
        )
    )
    entries: list[BaseModel] = []
    for one in [k.strip() for k in key.split(",") if k.strip()]:
        found = every.by_key().get(one)
        if found is None:
            raise RefusedError(f"no {kind} candidate {one}")
        entries.append(
            model(
                **{keyfield: one},
                review_sha256=found.review_sha256,
                checks=lg.Checks(**checks),
                **base,
            )
        )
    return entries, lg.LEDGER_PATH, lambda es, now: lg.ledger_problems(es, every, now)


def _role_profile(_kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.part_v.artifact import whole_corpus
    from scripts.role_profile import ledger as pl
    from scripts.role_profile.candidates import read_profiles

    profiles = read_profiles(whole_corpus())
    found_profile = profiles.by_key().get(key)
    if found_profile is None:
        raise RefusedError(f"no role profile {key}")
    profile_entry: BaseModel = pl.ProfileDecision(
        role_key=key,
        review_sha256=found_profile.review_sha256,
        checks=pl.Checks(**checks),
        **base,
    )
    return (
        [profile_entry],
        pl.LEDGER_PATH,
        lambda es, now: pl.ledger_problems(es, profiles, now),
    )


def _amendment_act(_kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    """One line per Act number (comma-separated), each bound to its extracted version and its
    own official file (not the Constitution PDF)."""
    from scripts.amendments import ledger as al

    records = al.read_extraction()
    fields = {k: v for k, v in base.items() if k != "source_sha256"}
    lines: list[BaseModel] = []
    for number in [k.strip() for k in key.split(",") if k.strip()]:
        if not number.isdigit() or int(number) not in records:
            raise RefusedError(f"no Act {number} in the extraction")
        record = records[int(number)]
        lines.append(
            al.ActDecision(
                act_number=int(number),
                review_sha256=al.review_fingerprint(record),
                file_sha256=record["file_sha256"],
                checks=al.Checks(**checks),
                **fields,
            )
        )
    if not lines:
        raise RefusedError("no Act number given")
    return lines, al.LEDGER_PATH, lambda es, now: al.ledger_problems(es, records, now)


def _quiz_question(_kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.part_iii.artifact import read_artifact
    from scripts.quiz import ledger as ql
    from scripts.quiz.candidates import read_candidates as read_quiz

    quiz = read_quiz(read_artifact())
    found_q = quiz.by_key().get(key)
    if found_q is None:
        raise RefusedError(f"no quiz question {key}")
    question: BaseModel = ql.QuestionDecision(
        kind="question",
        candidate_key=key,
        review_sha256=found_q.review_sha256,
        checks=ql.QuestionChecks(**checks),
        **base,
    )
    return [question], ql.LEDGER_PATH, lambda es, now: ql.ledger_problems(es, quiz, now)


def _learn_module(_kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.part_iii.learn_artifact import read_learn_artifact
    from scripts.part_iii.learn_ledger import LearnChecks, LearnLedgerEntry
    from scripts.part_iii.learn_ledger import ledger_problems as learn_problems

    learn = read_learn_artifact()
    module = next((m for m in learn.modules if str(m.order_index) == key), None)
    if module is None:
        raise RefusedError(f"no Learn module {key}")
    base = {k: v for k, v in base.items() if k != "decision" or v != "changes_requested"}
    learn_entry: BaseModel = LearnLedgerEntry(
        order_index=module.order_index,
        title=module.title,
        review_sha256=module.review_sha256,
        checks=LearnChecks(**checks),
        **base,
    )
    return [learn_entry], LEARN_LEDGER_PATH, lambda es, now: learn_problems(es, learn, now)


def _constitution(kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    from scripts.constitution import review
    from scripts.constitution.explanations import read_drafts
    from scripts.constitution.load import read_corpus

    target = kind.removeprefix("constitution_")
    corpus = read_corpus()
    drafts, errors = read_drafts()
    if errors:
        raise RefusedError(f"the explanation drafts do not check: {errors[:3]}")
    records = {r["key"]: r for r in corpus.records}
    by_key = {d.key: d for d in drafts}
    lines: list[BaseModel] = []
    for one in key.split(","):
        record = records.get(one.strip())
        if record is None:
            raise RefusedError(f"no record {one.strip()} in the extraction")
        fingerprint = review.expected_review_sha256(target, record, by_key)
        if fingerprint is None:
            raise RefusedError(f"{record['key']} has no {target} to review")
        lines.append(
            review.ConstitutionDecision(
                target=target,  # type: ignore[arg-type]
                key=record["key"],
                text_sha256=record["text_sha256"],
                review_sha256=fingerprint,
                checks=checks,
                **base,
            )
        )
    return (
        lines,
        review.LEDGER_PATH,
        lambda es, now: review.ledger_problems(es, corpus, drafts, now),
    )


KINDS = {
    "part_v": _part_v,
    "role_play": _candidate_kind,
    "scenario": _candidate_kind,
    "lesson": _candidate_kind,
    "role_profile": _role_profile,
    "quiz_question": _quiz_question,
    "learn_module": _learn_module,
    "constitution_text": _constitution,
    "constitution_explanation": _constitution,
    "constitution_layout": _constitution,
    "amendment_act": _amendment_act,
}


def _entries(kind: str, key: str, base: dict[str, Any], checks: dict[str, bool]) -> Entries:
    """The ledger lines for one decision, the ledger path and a problems function."""
    if kind not in KINDS:
        raise RefusedError(f"unknown kind {kind}")
    return KINDS[kind](kind, key, base, checks)


def _check_mode(args: argparse.Namespace) -> None:
    if args.standing_authorization == bool(args.quote):
        raise RefusedError("give the owner's --quote, or --standing-authorization, not both")
    if args.standing_authorization and args.reviewer == OWNER_EMAIL:
        raise RefusedError("agent-prepared content names the agent's account, not the owner")


def _notes(args: argparse.Namespace, now: datetime) -> str:
    if args.standing_authorization:
        return (
            "Agent-prepared and source-checked (validator passed; agent checks recorded: "
            f"{', '.join(args.confirmed) or 'none'}); published under the owner's standing "
            f"authorization of {STANDING_AUTHORIZATION_DATE} (owner-decisions.md). "
            "Not reviewed personally by the owner."
        )
    return (
        "Recorded by the coding agent from the owner's chat message of "
        f'{now:%Y-%m-%d}: "{args.quote}"'
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=sorted(CHECKS))
    parser.add_argument("key")
    parser.add_argument("decision", choices=["approved", "rejected", "changes_requested"])
    parser.add_argument("--reviewer", required=True, help="the owner's reviewer email")
    parser.add_argument("--quote", help="the owner's words, verbatim")
    parser.add_argument(
        "--standing-authorization",
        action="store_true",
        help="agent-prepared content published under the owner's 1 Nov 2026 authorization",
    )
    parser.add_argument("--confirmed", nargs="*", default=[], help="checks the owner confirmed")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    now = datetime.now(UTC).replace(microsecond=0)
    names = CHECKS[args.kind]
    unknown = sorted(set(args.confirmed) - set(names))
    try:
        if unknown:
            raise RefusedError(f"not a check for {args.kind}: {unknown}")
        _check_mode(args)
        if args.decision == "approved" and set(args.confirmed) != set(names):
            raise RefusedError(f"an approval needs the owner to confirm every check: {list(names)}")
        no_changes = (
            "part_v",
            "learn_module",
            "amendment_act",
            *(k for k in CHECKS if k.startswith("constitution_")),
        )
        if args.kind in no_changes and args.decision == "changes_requested":
            raise RefusedError("this ledger takes approved or rejected only")
        checks = {n: n in args.confirmed for n in names}
        base = {
            "source_sha256": EXPECTED_SHA256,
            "reviewer_email": args.reviewer,
            "reviewed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "decision": args.decision,
            "notes": _notes(args, now),
        }
        entries, path, problems_of = _entries(args.kind, args.key, base, checks)
        existing: list[BaseModel] = []
        if path.exists():
            if args.kind == "quiz_question":
                from scripts.quiz.ledger import read_quiz_ledger

                existing = list(read_quiz_ledger(path))
            else:
                model = type(entries[0])
                existing = [
                    model.model_validate_json(line)
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
        problems = problems_of([*existing, *entries], now)
        if problems:
            raise RefusedError("; ".join(problems))
    except RefusedError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return 1
    lines = "".join(json.dumps(e.model_dump(mode="json"), sort_keys=True) + "\n" for e in entries)
    if args.dry_run:
        sys.stdout.write(lines)
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as ledger:
        ledger.write(lines)
    sys.stdout.write(f"Recorded {len(entries)} decision line(s) in {path.name}.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
