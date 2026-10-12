# ADR 0014 — Phase 6 Progress, XP and Quiz decisions

- **Status:** Accepted (owner approval 2026-10-12, under the owner's delegated authority for
  routine decisions and an explicit approval for migration 0008 and spec v3.4)
- **Date:** 2026-10-12
- **Phase:** 6 (Progress, XP and Quiz backend)
- **Decision owner:** project owner
- **Requirements:** REQ-API-009/010/011/014, REQ-XP-002–010, REQ-PRG-002–006, REQ-QZ-001–006,
  REQ-CACHE-006/008, REQ-JSN-001–003, REQ-DB-004, REQ-ACC-004, REQ-MOD-002

## Specification change

`docs/purpose.md` moves from v3.3 to v3.4 in the sections these decisions touch only:
the change note, §9.5 (REQ-API-014), §9.6 (two write limits), §10.1
(`request_idempotency`), §10.7 (attempt history columns, REQ-QZ-006), §11 (`GivenAnswer`,
`correct_answer_snapshot`), §23 (REQ-XP-010) and §34 (two conflict messages).

| | SHA-256 of `docs/purpose.md` |
|---|---|
| Before (v3.3, the preservation hash in ADR 0013) | `5d81fed016978f460a74a2d92369f62789396eee9b4c596da60c2469842fdca4` |
| After (v3.4) | `0162e93cb7f8ddbfa74f7e33563aa92c6dc68c5e33dc712da77091cfed973f44` |

The v3.3 hash is superseded for these authorized edits only.

## Decisions

### D1 Durable request idempotency (migration 0008)

- `request_idempotency(user_id FK CASCADE, endpoint idempotency_endpoint, idempotency_key,
  payload_fingerprint, content_type, content_id, quiz_attempt_id FK CASCADE NULL,
  progress_status NULL, completed_at NULL, xp_awarded, xp_total, streak_days)`, with
  `UNIQUE (user_id, endpoint, idempotency_key)` and checks on key length (8–128),
  fingerprint length (64) and non-negative numbers.
- The fingerprint is SHA-256 of the canonical payload, **target resource included**: a
  progress event's content, or a quiz attempt's quiz id, version and answers (sorted by
  question id, option ids sorted, so order carries no meaning).
- The row is written in the same PostgreSQL transaction as the request's effects (progress
  row, attempt and answers, ledger rows, totals). Each write locks the account's
  `user_progress` row first, and looks the key up again under that lock, so concurrent
  first requests with one key apply once; the unique constraint is the final guarantee.
- Same key and payload: the stored original result, `meta.replayed: true` (a quiz replay
  is 200, a new attempt 201), nothing applied. Same key, other payload: 409
  `CONFLICT_IDEMPOTENCY_KEY_REUSED`. Both hold at any age and whatever Redis holds.
- A rolled-back request leaves no row and nothing in Redis reserves a key, so its retry is
  a first request and loses no reward it is eligible for. A 400, 404 or 409 writes nothing,
  so the key stays free.
- **Redis is a result cache only**: a committed result, with its fingerprint, for 24 hours.
  A miss, a lost key or any Redis failure falls through to PostgreSQL; a cache write that
  fails after the commit is logged and changes nothing.
- **Retention:** rows are deleted with the account (`ON DELETE CASCADE`, REQ-ACC-004). There
  is no other expiry or pruning; a retry-horizon retention policy is pending approval.
- Replays never bypass authentication, validation or the rate limit: the key is looked up
  only after all three, per user.

### D2 Stable quiz attempts

- `quiz_attempt.quiz_version` (nullable, 64-character digest); `answer.correct_answer_snapshot`
  (`CorrectAnswer`, nullable) and `answer.explanation_snapshot` (nullable); and the
  `answer.given_answer` contract `GivenAnswer` (ADR 0010 addendum, resolving C3 for the
  gradable types only).
- Grading holds the quiz and its served questions `FOR SHARE` to the commit, so a graded
  question cannot be edited or withdrawn, nor the quiz unpublished, mid-attempt. A row lock
  cannot stop a new question being inserted, so the served membership is re-read under the
  account lock just before the attempt is written; a change is 409 `CONFLICT_QUIZ_CHANGED`
  and nothing is written.
- **Membership changes after the final read are not blocked.** The re-read is an ordinary
  `SELECT` under READ COMMITTED, not a predicate lock: a question inserted, promoted to
  `verified`, or moved into the quiz after it, but before the attempt commits, is neither
  blocked nor detected. The attempt is still coherent: the quiz row and every graded
  question are held `FOR SHARE` to the commit, and the attempt persists the version it was
  submitted for (`quiz_attempt.quiz_version`, REQ-QZ-006) and each graded question's
  choice, correctness, key and explanation. It is equivalent to an attempt that committed
  just before the concurrent write.
- **Content-write convention (required of future writers):** no application code writes
  quizzes or questions today. Any future loader or review tool that changes a quiz's
  question membership or a question's served status must update the parent `quiz` row in
  the same transaction, so it waits on an in-flight attempt's share lock rather than
  relying on the re-read. This is not enforced by the database and must be implemented and
  tested with that writer.
- Results, first or replayed, are built from the attempt's rows only. Answers are returned
  in question order (`question.created_at`, then `id`, neither of which an edit changes); no
  current prompt, key, explanation or timestamp is read.
- **Legacy attempts** (before 0008): `history_available: false`, `null` choices, keys and
  explanations; the stored score and counts, and the XP its own ledger rows hold, are
  returned. Nothing is reconstructed from current content.

### D3 Rewards (REQ-XP-010)

First completion: Article 5, Learn module 20, quiz 10 + 2 per correct answer. Repeat: 1, 2
and 2; at most once per activity per local date (profile offset), and at most 10 repeat XP
per rolling 24 hours of server time, so a timezone edit cannot reopen the allowance.
`started` earns 0. No level formula is invented; `level` is not returned.

### D4 Write rate limits

Distributed Redis limiter groups, per authenticated user: progress writes 120/min and
1,000/hour; quiz attempts 20/min and 120/hour. Order: authentication (401), validation
(400, never counted), the limit, then the idempotency lookup — a replay counts. Over the
limit: 429 `RATE_LIMITED`, `Retry-After`, `X-RateLimit-*` (the binding window). No
in-process limiter.

### D5 Error wording

`CONFLICT_IDEMPOTENCY_KEY_REUSED`: "This request key was already used for a different
request." `CONFLICT_QUIZ_CHANGED`: "This quiz has changed. Reload it before submitting."

## Migration 0008 downgrade — data loss

The downgrade **destroys data** and is not a harmless rollback: it drops
`request_idempotency` (every durable binding and original result: a key replayed afterwards
is treated as new) and the three history columns (each attempt's graded version, correct
answers and explanations). `answer.given_answer` values stay in 0007's column. Run it only
where that loss is acceptable (REQ-DB-004).

## Unchanged open issues

- `quiz_attempt.started_at` meaning (stays NULL).
- Presentation of the `*_match` types; `visual_interpretation`, `video_interpretation` and
  `role_play_decision` (modules not built). Quizzes containing them are not served.
- Analytics `properties` (§11 cites a §24.4 that does not exist; only `{}` is accepted) and
  the analytics events table (ADR 0010 C8).
- Purge policy and reviewer retention (ADR 0010 C1).
- Durable-identity retention horizon (D1).

## Not covered

Mobile integration (offline queue, quiz and summary screens, the two new codes in the
mobile catalog) and human authoring and review of quizzes.
