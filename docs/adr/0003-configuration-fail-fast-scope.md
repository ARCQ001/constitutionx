# ADR 0003 — Which configuration variables fail fast, and when

- **Status:** Accepted
- **Date:** 2026-09-09
- **Phase:** 0
- **Requirements:** REQ-ENV-001, REQ-ENV-002, REQ-ENV-004, REQ-SEC-015, REQ-SEC-017

## Context

REQ-ENV-004: "Startup fails fast with a clear message if a required variable is
missing." Section 39 lists roughly thirty variables spanning PostgreSQL, Redis,
Gemini, Pinecone, object storage and the CDN.

Taken as "every section 39 variable is required at every startup", the Phase 0
service could not start at all: it has no database, no Redis, no vector index and
no storage bucket. Demanding a `PINECONE_API_KEY` from a process that never opens
a Pinecone connection also trains everyone to paste dummy credentials into their
environment, which is the opposite of the secret hygiene section 32.3 wants.

## Decision

`backend/app/core/config.py` declares **every** section 39 variable, so the
configuration surface is complete and greppable from day one. Requiredness is
expressed in the type:

- A field with **no default** is required. A missing value aborts startup with a
  message naming the variables (REQ-ENV-004).
- A field typed `| None` belongs to a subsystem that is not wired yet. It becomes
  required in the phase that activates it.

Phase 0's required set is `APP_ENV`, `LOG_LEVEL`, `API_BASE_PATH`.

Activation schedule, matching section 42:

| Phase | Becomes required |
|---|---|
| 2 | `REDIS_URL`, `CORS_ALLOWED_ORIGINS`, `RATE_LIMIT_ENABLED` |
| 3 | `DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` |
| 4 | `JWT_SECRET`, `JWT_ACCESS_TTL_SECONDS`, `JWT_REFRESH_TTL_SECONDS` |
| 8 | the `MEDIA_*` set |
| 11 | `EMBEDDING_MODEL`, `EMBEDDING_DIM`, the `PINECONE_*` set, `RETRIEVAL_*`, `RAG_CONTEXT_TOKEN_BUDGET` |
| 12 | the `GEMINI_*` set |

Moving a variable into the required set is part of the phase that wires its
subsystem, not a separate decision.

Two constraints are enforced now even though their subsystem arrives later,
because they are cheap and their absence is expensive:

- `MEDIA_SIGNED_URL_TTL_SECONDS` is capped at 900 seconds (REQ-VID-033).
- `API_BASE_PATH` must be absolute with no trailing slash (section 9.1).

REQ-RAG-002 — `EMBEDDING_DIM` must match the Pinecone index dimension at startup,
not silently at query time — is a **Phase 11 startup assertion**, not a config
validator, because it requires a live call to Pinecone. It is recorded here so it
is not lost between the two phases.

## Consequences

- The Phase 0 service starts with three variables, and every one of them is real.
- `backend/.env.example` lists all section 39 names with no values, grouped by
  activating phase, so the full surface stays visible.
- A developer never holds a credential for a subsystem they are not running,
  which is what REQ-ENV-002 is protecting.
- The failure message names variables only, never values, so a malformed secret
  cannot leak into a log or crash report (REQ-OBS-003).
