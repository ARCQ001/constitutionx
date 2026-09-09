# ADR 0002 — CI gate activation schedule

- **Status:** Accepted
- **Date:** 2026-09-09
- **Phase:** 0
- **Requirements:** REQ-CI-001, REQ-CI-002, REQ-CI-006, REQ-PHZ-001, REQ-AGT-012

## Context

Section 38 lists thirteen blocking CI stages. Four of them have no subject at
Phase 0:

| Stage | Subject | First exists in |
|---|---|---|
| 9 | Flutter coverage floors | Phase 1 (design system, first screens) |
| 11 | `alembic upgrade head` / `downgrade base` | Phase 3 (section 10 schema) |
| 12 | Seed and content validation | Phase 3+ (rules, nodes, JSONB rows) |
| 7b | `backend/app/domain/` 90% floor | Phase 13+ (Rule Engine, XP, rubric) |

There is no version of these stages that can pass meaningfully against an empty
directory. Asserting 90% coverage over zero domain modules is not a gate; it is a
green light with no opinion.

Section 42 anticipates this. Phase 0's scope is written as "CI **skeleton**", and
"all section 38 gates blocking" is Phase 22's exit gate. The two sections are
consistent; this record states how that is implemented so nobody later mistakes
the schedule for a weakened gate.

## Decision

`.github/workflows/ci.yml` declares **all thirteen stages from Phase 0**, in the
order section 38 lists them. Every stage whose subject exists is blocking now:

- 1 format, 2 lint, 3 types — blocking (backend and Flutter)
- 4 secret scan — blocking, and runs independently of every other job
- 5 dependency vulnerability scan — blocking
- 6 backend tests, 7 backend coverage floor 80% — blocking
- 8 Flutter tests — blocking
- 10 boundary checks — blocking
- 13 build verification — blocking

The four stages above are present as real steps that **detect their own subject**
and pass with an explicit message while it does not exist. Each carries the phase
that activates it. Once the subject appears, the step fails loudly rather than
skipping — stages 11 and 12 already `exit 1` if `alembic.ini` or a migrations
directory shows up before the gate is implemented.

This is deliberately not a `continue-on-error` or a commented-out job. A gate is
either exercising its subject or announcing that its subject does not exist yet.

## Consequences

- Phase 0 satisfies its own exit gate ("CI runs; secret scan active") without any
  stage pretending to check something.
- The path to Phase 22 is additive: implement the gate, delete the guard.
- Removing or loosening an *active* gate remains a specification change
  (REQ-CI-006). This record does not authorise that.
- A migration or seed file added without its gate turns CI red immediately, which
  is the intended failure direction.

## Tooling notes

Section 38 mandates the stages but names no tools. Chosen at implementation time,
recorded here under REQ-DOC-006:

- **Stage 5 (dependency scan):** `pip-audit`, the PyPA project. CI-only; not an
  application dependency, so section 8.2 is untouched. Dart has no equivalent
  first-party audit command; Flutter dependency scanning is revisited when the
  Phase 1 package set is pinned.
- **Stage 4 (secret scan):** implemented as shell against the section 43.2 pattern
  list rather than a third-party action, so the rules are readable and reviewable
  in the workflow itself (REQ-CI-006).
- **Actions used:** `actions/checkout`, `actions/setup-python`, `actions/setup-java`
  (all GitHub-published) and `subosito/flutter-action` for the Flutter toolchain.
