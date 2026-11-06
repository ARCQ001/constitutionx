# ADR 0015 — Role Play review, versioning, history and XP

- **Status:** Accepted (owner approval 2026-10-17: D1 "approved in scope", D2 "approved")
- **Date:** 2026-10-17
- **Decision owner:** project owner
- **Requirements:** REQ-RP-001–015, REQ-REV-002/005, REQ-CNT-006/009, REQ-API-009/010,
  REQ-XP-003–008, REQ-DB-004, REQ-MOD-003

## Context

§10.6 gave `role` and `role_play_scenario` no review columns and `content_type` no Role Play value,
so Role Play content could not meet REQ-REV-005 ("nothing reaches users as authoritative without a
`reviewer_id`"). REQ-XP-010 defined no XP for a completed session, although §19.1 ends a session
with XP. §9.5 lists a role-play decision as a retryable state change, but the durable store of
migration 0008 had no Role Play endpoint.

## Specification change

`docs/purpose.md` §10.6 gains one paragraph after REQ-RP-001 ("Review, versioning and history"),
and nothing else changes.

| | SHA-256 of `docs/purpose.md` |
|---|---|
| Before (v3.4, ADR 0014) | `0162e93cb7f8ddbfa74f7e33563aa92c6dc68c5e33dc712da77091cfed973f44` |
| After | `063e0ed20dbdc97e8ed6c8aa8947295bc67cc5f355a3936025061beb8e276109` |

## Decisions

### D1 Review, versioning and history (migration 0009)

- `content_type` gains `role` and `role_play_scenario`. This **supersedes ADR 0010 A3 for Role Play
  only** (A3 had listed no Role Play value because no `content_type` column then needed one).
- `role` and `role_play_scenario`: `verification_status` NOT NULL DEFAULT `draft`, `reviewer_id`
  FK `user` RESTRICT, `reviewed_at`. `role_play_scenario` also: `version` NOT NULL DEFAULT `'1'`,
  `supersedes_id` FK `role_play_scenario` RESTRICT, UNIQUE (`role_id`, `title`, `version`).
- **Serving:** a scenario is served only when it and its role are `verified`. Anything else is 404 to
  lists and new sessions. An active session whose scenario stops being served keeps its history
  but takes no new decision (409 `CONFLICT_INVALID_TRANSITION`).
- **Corrections** are new versions (`supersedes_id`); reviewed rows are never edited. The content
  tooling enforces this; there are no triggers (ADR 0010 P3-D17).
- **History:** `role_play_step` keeps `explanation_snapshot`, `consequence_snapshot`,
  `citations_snapshot` (→ `CitationList`) and `rubric_version`, written with the step, so a session
  stays readable whatever later happens to its content (the 0008 precedent for quiz answers).
- **Idempotency:** `idempotency_endpoint` gains `role_play.decisions`;
  `request_idempotency.role_play_step_id` (FK `role_play_step` CASCADE) is the step a record replays.
  Same key and payload → the original result (200, `meta.replayed`); same key, other payload → 409.
- Existing rows become `draft` / version `'1'`; existing steps keep NULL snapshots.
- **Downgrade** drops these columns and their data; PostgreSQL cannot drop enum values, so the three
  added values remain (unused) after a downgrade, and re-upgrading is safe (`IF NOT EXISTS`).

### D2 XP for a completed session

- **15 XP** for the first completed session of a scenario, **once per user per scenario**, no repeat
  award. Keyed to the scenario's first version (the `supersedes_id` chain), so a corrected version
  never awards the same user again. The value lives only in `domain/gamification/xp_table.py`
  (`Activity.ROLE_PLAY`, `XpEventType.ROLE_PLAY_COMPLETED`).
- Awarded in the decision's transaction through the existing ledger (REQ-XP-004/005), under the
  account's totals lock, so retries and concurrent submissions award once (tested).
- The session score stays separate: the deterministic sum of step deltas (REQ-RP-012), bounded by
  the versioned rubric `domain/role_play/scoring_rubric.py` (deltas within −10…10, at most 50 steps).

## Not covered

Authoring and owner review of Role Play content (a reviewed-content loader and ledger, as for quizzes)
and the mobile screens are delivered separately; until content is reviewed, nothing is served.
