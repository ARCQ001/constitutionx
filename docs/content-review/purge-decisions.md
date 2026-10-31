# Account purge — exact proposal for the two open decisions (for owner decision)

Written 2026-10-19, revised the same day. **Nothing here is approved.** The reviewer
restriction (`reviewer_id → user ON DELETE RESTRICT`) stays exactly as it is until an amendment
is approved. The purge job is not built (ADR 0011 L1). Built and tested: the AI-data step a purge
calls (`purge_ai_data`: vectors first, rows only after the store confirms, a failed run deletes
nothing) and the deletion request (`DELETE /auth/me`, 30-day `purge_after`).

## C1 — accounts that reviewed content

**Where the restriction applies.** `content_review` (`reviewer_id NOT NULL`, append-only history),
and the `reviewer_id` of `article`, `case`, `institution`, `concept`, `learning_module`,
`question`, `role`, `role_play_scenario`, `scenario`, `scenario_rule`, `video`, `visual_module`.

**What retained records show today.** No API returns `reviewer_id` or any reviewer field
(`app/schemas/articles.py`, `cases.py`, `concepts.py` exclude it), so learners see no reviewer
identity. Attribution is internal: `content_review` rows and the review ledgers in
`backend/data/processed/reviews/` (which hold the reviewer's email in the repository, outside the
database).

A credential-less row is **not** anonymous. Proposal A keeps the minimum needed for attribution
and removes the rest:

| Field / data | Proposal A | Why |
|---|---|---|
| `user.id` | **kept** | The target of every `reviewer_id`; changing it would edit append-only history |
| `display_name` | **kept** | Human-readable attribution in internal review records |
| `email` | **replaced** by `purged-<id>@invalid.constitutionx` (unique, non-routable) | Contact data is not needed to read attribution; this also frees the address for a new account. *Alternative A2 (your call):* keep the email if you need to reach or identify the reviewer later for accountability |
| `password_hash` | replaced by an unusable marker (cannot match any password) | No sign-in |
| `timezone_offset_minutes`, `last_login_at` | cleared | Personal / behavioural |
| `status` | `disabled` (existing value) | Sign-in already refuses `disabled` (`FORBIDDEN_ACCOUNT_DISABLED`) |
| `deletion_requested_at`, `purge_after` | kept | Record that the deletion request was honoured |
| refresh tokens, device tokens, idempotency records | **deleted** | Credentials and session machinery |
| progress, XP events, achievements, bookmarks, quiz attempts and answers, role-play sessions and steps, scenario sessions, video progress | **deleted** | Learner data |
| AI threads, messages, reports, user documents, pages, chunks, staged bytes, Chroma vectors | **deleted** (vectors first) | C9 |
| review ledger files in the repository | unchanged | Audit record; they already name the reviewer |

**Sign-in and reactivation are prevented** by existing rules: login refuses `disabled`; account
restoration only accepts `deletion_requested` before `purge_after`; no endpoint re-enables a
`disabled` account; the unusable password marker cannot be matched.

**What retained review records display.** In the app: nothing changes (no reviewer is shown).
Internally: the retained `display_name` against the review. If you prefer, internal views can
show "Former reviewer" instead — a display rule, not a data change.

**Failed vector deletion.** The purge job runs only for accounts whose `purge_after` has passed.
Those accounts are `deletion_requested`: sign-in is refused (`FORBIDDEN_ACCOUNT_DELETION_PENDING`)
and restoration is refused at or after `purge_after`, so the account cannot reach its data while
the purge is pending. Each run deletes vectors first; if Chroma cannot be reached, nothing else is
deleted, the account stays `deletion_requested`, and the next run retries. Only after vectors are
gone are rows deleted and the account finished (deleted, or retained as above).

**Exact contract and schema changes needed for A.**
- §47 REQ-ACC-004: "For an account that is the reviewer of any content, the user row is retained
  as an attribution record (id, display name; email replaced by a non-routable placeholder [or
  kept, A2]); every other listed item is purged."
- §47 REQ-ACC-007: the purge test asserts no table holds the user except `reviewer_id` /
  `content_review.reviewer_id` references to a retained attribution row with no credentials and
  `status = disabled`.
- §47.1: the deletion screen tells a reviewer, before confirming, that their name stays on
  reviews they made.
- Schema: **none** (existing columns and enum values suffice). No migration.

*Alternative B:* a separate `reviewer` identity table referenced by review rows instead of `user`.
Cleaner if reviewers will be people other than the owner; needs a migration that moves existing
references. Not recommended for this release.

## C8 — notification preferences and analytics rows

These tables **do not exist**: §10 defines none, and there is no model, migration or code for them
(ADR 0011 L2). Purge reports must list them as **absent**, never as purged. Proposed §10 note: any
future table keyed to `user_id` must `CASCADE` from `user` and be added to the purge test; the
REQ-ACC-007 test (no table holds the user after purge) then catches an omission automatically.

## What approval unlocks
The purge job: for each account past `purge_after` — AI data first (vectors, then rows), then
learner data, then the user row deleted or retained per C1 — with completion recorded and
automatic retry on any store failure.
