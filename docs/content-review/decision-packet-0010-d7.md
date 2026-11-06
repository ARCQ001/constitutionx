# Decision packet — migration 0010 and D7 (both pending)

Written 2026-10-18. Neither is approved. Approving one does not approve the other, and neither
approves educational content or the AI Teacher contract items C1–C13.

## Migration 0010 — AI Teacher tables (apply to `constitutionx_demo`?)

| | Exact effect |
|---|---|
| Adds | 6 tables: `ai_thread`, `ai_message`, `user_document`, `user_document_page`, `user_document_chunk`, `ai_report`; 4 enum types: `ai_message_role`, `ai_message_outcome`, `user_document_status`, `page_text_status` (`text`, `scanned`, `empty`, `ocr`); indexes on owner/thread/document columns |
| Changes to existing tables/rows | **None.** No existing column, constraint, enum or row is touched |
| Data stored | Users' questions and served answers, document metadata, page states, extracted text chunks — all cascade from `user`; never PDF bytes |
| Prerequisite for | AI Teacher on the demo backend (conversations, document upload, reports) |
| Rollback (downgrade) | Drops all six tables **and every AI Teacher row in them** (threads, messages, documents, chunks, reports) and drops the four enum types (they are new types, so they can be dropped). Vectors in Chroma are not removed by a migration: delete documents through the app (or the sweep) first |
| How it would be applied | As 0009 was: confirm target and revision 0009, recoverable `pg_dump` backup, fingerprint every existing table, `alembic upgrade 0010`, verify all fingerprints unchanged and Auth/Articles/XP intact |
| Compatibility | Needs revision 0009 (the demo DB is at 0009). App code works with or without it: while AI is switched off, every AI Teacher endpoint answers 503 before touching these tables |
| Backup procedure | `pg_dump -Fc` of `constitutionx_demo` into the private, user-only folder `C:\Users\Dell\.constitutionx\backups`, checked with `pg_restore --list`, SHA-256 recorded |
| Verified so far | Upgrade/downgrade cycles and the schema contract pass on the guarded test DB; never run on the demo DB |

## D7 — review columns for Scenario Engine content (migration 0011, written and tested on the test DB only)

| | Exact effect |
|---|---|
| Why | `scenario` and `scenario_rule` have no review status, so rules could not be served "only after review" (REQ-REV-005) — the same gap 0009 closed for Role Play |
| Adds to `scenario` | `verification_status` NOT NULL DEFAULT `draft`, `reviewer_id` → `user` RESTRICT, `reviewed_at`, `supersedes_id` → `scenario` RESTRICT |
| Adds to `scenario_rule` | `verification_status` NOT NULL DEFAULT `draft`, `reviewer_id` → `user` RESTRICT, `reviewed_at` |
| Enum | `content_type` gains `scenario_rule` (for review records) |
| Existing rows | Scenario tables are empty on the demo DB: no row changes |
| Serving rule | A scenario is analysed only with verified rules of a verified scenario; anything else → honest "not available" |
| Rollback | Drops the added columns and their data; the added enum value remains (PostgreSQL cannot drop enum values), unused and harmless |
| Chain | 0011 follows 0010 in the migration chain. If D7 is approved and 0010 is not, 0011 is re-parented onto 0009 before it is applied |
| Built meanwhile | Scenario API (`GET /scenarios`, `GET /scenarios/{id}`, `POST /scenarios/analyze`) serving only verified scenarios with verified rules, and the app screens; tested on the test DB |
| Also needed after approval | 1–2 drafted scenarios with rules for your source review |

## What continues without these decisions

Chroma retrieval, local OCR, the Scenario Engine graph and Rule Engine, the eval set, Role Play
content tooling and drafts, video transcode and signing, and every test on the guarded test DB.
