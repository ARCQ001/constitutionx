# ADR 0010 — Phase 3 schema decisions and open specification conflicts

- **Status:** Accepted
- **Date:** 2026-09-26
- **Phase:** 3 (PostgreSQL + Alembic)
- **Decision owner:** project owner, through the Phase 3 decision memo (P3-D1–D21, A1–A6)
- **Requirements:** REQ-PHZ-001 (Phase 3 gate), REQ-DB-001–005, REQ-GRN-004, REQ-TECH-001,
  REQ-JSN-001–003, REQ-CI-001/002/004/006, REQ-ENV-004, REQ-OBS-005, REQ-PERF-004,
  REQ-SEC-013, REQ-MOD-003, REQ-DOC-007, REQ-ACC-004/005/007, REQ-CNT-002/005/006/009

## Context

Phase 3 builds the section 10 schema: 39 tables, reversible Alembic migrations,
the section 11 JSONB contracts and CI stages 11 and 12. Section 10 is precise in
many places and silent or self-contradictory in others: some columns have no type,
most have no nullability marker, one JSONB column has no contract, one enum has no
value list, and some rules elsewhere in the specification assume tables section 10
does not define.

Section 0.3 forbids silent interpretation. This record states every interpretation
Phase 3 needed, the decision taken, and every conflict that remains open. It does
not change `docs/purpose.md`, and it resolves none of the conflicts listed below;
each needs a controlled specification update at the point named.

## Decisions

### Stack and migrations

| # | Decision |
|---|---|
| P3-D1 | SQLAlchemy async + Alembic (named in section 8.2) + **asyncpg** as the driver; not psycopg 3. Pinned after checking current releases: `sqlalchemy[asyncio]==2.0.54`, `alembic==1.20.0`, `asyncpg==0.31.0`. SQLAlchemy stays on the maintained 2.0 line: 2.1.0 reached GA on 2026-09-24, after Alembic 1.20.0 was released. asyncpg's release notes do not mention PostgreSQL 18; compatibility is verified by the test suite against PostgreSQL 18.6 locally and in CI |
| P3-D2 / A1 | **PostgreSQL 18 is PROVISIONAL.** CI pins `postgres:18.6`, matching the development machine. This is **not** a production or deployment target: the specification names no provider and no version (C10). Phase 23 verifies the production version. The schema uses only features every currently supported major provides: `gen_random_uuid()` (core since 13), `citext` (a trusted extension since 13), native enums and `TIMESTAMPTZ` |
| P3-D3 | Seven revisions, `0001`–`0007`, one per section 10 subsection in order; `0001` has no parent (REQ-GRN-004). Each downgrade reverses exactly its upgrade. Constraint names come from a fixed naming convention; the one name longer than PostgreSQL's 63-character limit is given explicitly (`uq_content_relation_edge`). `0001` runs `CREATE EXTENSION IF NOT EXISTS citext` before creating `user`, and its downgrade runs `DROP EXTENSION IF EXISTS citext` **without CASCADE**, so it fails loudly rather than remove objects it did not create |
| P3-D20 | One branch (`feature/p03-postgresql-alembic`), one PR, eight commits, each testable on its own |

### Columns

| # | Decision |
|---|---|
| P3-D5 | **Option B.** `NOT NULL` applies only where: an ownership foreign key is mandatory; a column takes part in a section 10 `UNIQUE`; or a governance/provenance field is required by section 12 (`source_id` on authoritative content, `verification_status`, and `content_review`'s `reviewer_id`, `content_type` and `content_id`). Otherwise section 10's explicit `NULL` / `NOT NULL` markers apply, and an unmarked column is nullable. No other `NOT NULL` is added |
| A5 | `created_at` / `updated_at` are `NOT NULL DEFAULT now()` on every table. `content_source.authority` is `NOT NULL`. `content_source.effective_date` is **nullable** (C12). `verification_status` is `NOT NULL` with **no default** |
| P3-D6 | Explicit section 10 types are used as given. Unmarked text is `TEXT`, an unmarked point in time `TIMESTAMPTZ` (section 9.1: UTC), `learning_module.order_index` `INT` (as every other `order_index`) |
| A2 | `role_play_step.status` is `TEXT NULL`. `decision_outcome.status` is **not** reused (C5) |
| C4 | `quiz.difficulty` and `question.difficulty` are `TEXT NULL`. No vocabulary is invented |
| P3-D8 | A native PostgreSQL `ENUM` wherever section 10 says `ENUM`; 18 types in all. The Scenario Engine's and Role Play's status and difficulty enums are separate types even where their values coincide (REQ-MOD-003) |
| P3-D7 / A3 | `content_type` values are section 10 table names (REQ-DOC-007), one for each entity a `content_type` column must name: `article`, `case`, `institution`, `concept`, `learning_module`, `visual_module`, `video`, `video_caption`, `video_transcript`, `question`, `scenario`, `quiz`. **The Role Play value is omitted** (C2); a future migration adds it once the specification says which entity it means. `learn_module` and `role_play` (the section 25 API terms) are not used, and no API mapping is made in Phase 3 |
| P3-D10 | `supersedes_id` / `superseded_by_id` are foreign keys only on `content_source`, where section 10 declares them. On `article` and `video` they are plain UUIDs, as section 10 lists them. No supersession columns are added elsewhere (C7) |

### Integrity

| # | Decision |
|---|---|
| P3-D9 | Every foreign key has an explicit `ON DELETE`. A user-owned row → `user`: `CASCADE` (section 10 annotates `refresh_token`, `device_token`, `video_progress`; REQ-ACC-004 lists the rest). An owned child → its parent: `CASCADE` (as section 10 annotates for diagram nodes/edges and video captions/transcripts; likewise rules, outcomes, options, questions, answers, steps). A reference to content or a source, including from user data: `RESTRICT` (REQ-ACC-005, REQ-CNT-005). `decision_outcome.next_node_id`: explicit `NO ACTION`, so a node another outcome still leads to cannot be deleted. **Correction to the decision memo:** the memo said a whole tree would then delete in one statement. Verification on PostgreSQL 18.6 showed otherwise: cascades run as nested trigger queries, so the `NO ACTION` check on a deleted node can fire before the cascade two levels away (node → option → outcome) removes the outcome that links to it. A single `DELETE` of a role or scenario is therefore refused while such a link exists; the tree deletes once its `next_node_id` links are cleared. Content is superseded rather than deleted (REQ-CNT-005), so this is not a product path. Making the constraint `DEFERRABLE INITIALLY DEFERRED` would allow a one-statement delete; that would be a new decision, not taken here |
| P3-D4 | Every `reviewer_id → user` is `RESTRICT` (C1) |
| P3-D16 | Indexes are exactly section 10's eleven, plus those PostgreSQL creates for primary keys and unique constraints. No foreign-key or workload indexes (C11) |
| P3-D17 | No triggers. Append-only history (`content_review`, `xp_event`) and "verified requires a reviewer" (REQ-CNT-009) are enforced by the services of later phases |

### JSONB

| # | Decision |
|---|---|
| P3-D11 | Seventeen section 11 models in `app/schemas/jsonb/`, strict (`extra="forbid"`, no coercion — REQ-JSN-002) and frozen. Every key in a section 11 shape is required; `|null` means present and possibly null. Validation is JSON-mode strict: a JSON integer is accepted where section 11 says `float` (JSON has one number type); every other cross-type value is rejected. `PowerList`'s `citation_chunk_id`, listed without a type, takes the `str|null` type section 11 gives the same key in `KeyPoints`. Twenty JSONB columns use `ValidatedJSONB`; Python `None` is stored as SQL `NULL` |
| A4 | `answer.given_answer` **fails closed**: the column exists as section 10 requires, but every non-null write raises until the specification defines its contract. No model is invented and `CorrectAnswer` is not reused. **REQ-JSN-001 is satisfied for 20 of 21 JSONB columns, not all 21** (C3). The Dart counterparts REQ-JSN-001 calls for land with the phases that serve each column |

### Application, CI and tests

| # | Decision |
|---|---|
| P3-D15 | Only the engine, session factory, per-request session dependency and readiness wiring. No repositories, services, endpoints or business logic. Building the app opens no connection; the pool is released on shutdown. Each application instance has its own readiness registry and database on `app.state` |
| P3-D19 / D21 | The readiness check is named `database`, which closes the Phase 2 naming finding. An unreachable database, rejected credentials or no answer within the 2-second timeout gives the existing `503 UPSTREAM_UNAVAILABLE` envelope with `details [{"field": "database", "issue": "down"}]`. There is no global database exception mapper and no new endpoint |
| ADR 0003 | `DATABASE_URL`, `DB_POOL_SIZE` (≥ 1) and `DB_MAX_OVERFLOW` (≥ 0) are now required and must be a `postgresql+asyncpg://` URL. A failure names the variable, never the value |
| P3-D12 | CI stage 12 runs `scripts/validate_seed.py` on the database stage 11 migrated. Its checks: REQ-RULE-005 (citation well-formed, `source_id` resolves); REQ-RP-001; REQ-A11Y-004 (no blank text alternative); every JSONB value valid, and none at all in `answer.given_answer`. Phase 3 ships no seed content, so on CI it honestly reports **0 rows checked**; fixture tests prove every check |
| P3-D13 | CI runs PostgreSQL service containers with trust authentication, so no password exists in the workflow (REQ-CI-005). Stages 11 and 12 replace the ADR 0002 guards rather than loosening them |
| P3-D14 / A6 | The test suite uses `TEST_DATABASE_URL`, never the application's `DATABASE_URL`. Database tests **fail, never skip**, when it is missing (REQ-CI-002). It is never committed, printed, logged or asserted on |

### Local test database

Each developer creates this once, in their own superuser `psql` session. The agent
never asks for, sees or stores superuser credentials.

```sql
CREATE ROLE constitutionx_dev LOGIN PASSWORD '<chosen by the developer>';  -- not a superuser
CREATE DATABASE constitutionx_dev     OWNER constitutionx_dev;  -- the app, performance runs
CREATE DATABASE constitutionx_v3_test OWNER constitutionx_dev;  -- the test suite (empty)
```

The test database must be **new and empty**. On the Phase 3 development machine a
database named `constitutionx_test` already existed, holding legacy ConstitutionX
tables owned by another role. It was neither read nor modified: legacy data is
never reused or read for structure (REQ-GRN-003, REQ-GRN-006). Its disposition is
the project owner's decision and is outside Phase 3. The test suite now refuses
to migrate any database that holds a table outside this schema, or an unknown
migration revision, and reports only a count.

Owning each database lets the role create `citext`. The memo proposed `CREATEDB`
for a throwaway database per round-trip test. The implementation instead proves
freshness by migrating to `base` and asserting an empty schema, which avoids
string-built `CREATE DATABASE` SQL. The role therefore needs no `CREATEDB`: less
privilege, same guarantee.

The two URLs (`DATABASE_URL`, `TEST_DATABASE_URL`, both `postgresql+asyncpg://`
URLs) go in the developer's shell or in the git-ignored `backend/.env`, never in
a tracked file. A password containing reserved URL characters (`@ : / % # ?`)
must be percent-encoded.

## Open specification conflicts

None of these is resolved here. `docs/purpose.md` is unchanged.

| # | Gap or conflict | Phase 3 behaviour | Reason | Resolve by |
|---|---|---|---|---|
| C1 | Reviewer foreign keys against account purge: REQ-CNT-006, REQ-CNT-009 and REQ-REV-005 (review history append-only; verified needs a real reviewer) against REQ-ACC-004, REQ-ACC-005 and REQ-ACC-007 (purge removes every row holding the user) | `reviewer_id → user` is `RESTRICT`: a user who reviewed content cannot be deleted | The only choice that breaks no MUST at schema level. `CASCADE` would delete review history and content (REQ-CNT-006, REQ-ACC-005); `SET NULL` would edit append-only rows (REQ-CNT-006) and leave verified content without a reviewer (REQ-CNT-009) | **Before the Phase 4 purge work.** The broader purge conflict is **not** resolved |
| C2 | `content_type` has no value list in section 10, and section 25's API terms (`learn_module`, `role_play`) differ from the table names (`learning_module`, `role_play_scenario`) | Table names only; the Role Play value is omitted (A3) | REQ-DOC-007: the glossary and section 10 names are used exactly; which entity "Role Play" means is not stated | Before Phase 5 (first content API) for the API mapping; before Phase 14 for the Role Play value |
| C3 | `answer.given_answer` is JSONB in section 10 but has no section 11 model | Fails closed: every non-null write is refused; stage 12 flags any value | REQ-JSN-001: no free-form JSONB. No contract is invented | Before Phase 15 (Quiz) |
| C4 | `quiz.difficulty` and `question.difficulty` have no type or vocabulary | `TEXT NULL` | No vocabulary is invented; REQ-QZ-004's "difficulty assigned" is a publication rule | Before Phase 15 |
| C5 | `role_play_step.status` has no type, and nothing ties it to `decision_outcome.status` | `TEXT NULL` (A2) | Only an inference links the two | Before Phase 14 (Role Play) |
| C6 | REQ-RULE-005 wants every rule cited to a *verified* source, but `content_source` has no verification status | Stage 12 checks that the citation is well-formed and its `source_id` resolves | Nothing in the schema can say "verified" for a source | Before Phase 13 rule seeding |
| C7 | Section 12 (REQ-CNT-001) says every authoritative object carries its supersession links; section 10 gives them only to `content_source` (as FKs), `article` and `video` (as plain UUIDs) | Section 10 exactly; no columns added | REQ-AGT-013 | Before content versioning (Phase 5 / Phase 11) |
| C8 | Tables required elsewhere but absent from section 10: notification preferences (REQ-ACC-004, REQ-NTF-006, `PATCH /notifications/preferences`), analytics events (REQ-PRG-004, REQ-ACC-004, `POST /progress/events`), AI Teacher threads and messages (`GET /ai-teacher/threads/{id}`), the notifications list (`GET /notifications`) | Not created | REQ-AGT-013: no entity outside section 10 | Before Phases 12 and 17, the notifications work, and purge |
| C9 | Section 10 mixes explicit `NULL`, explicit `NOT NULL` and unmarked columns | Option B | Approved rule | Next specification revision |
| C10 | No deployment target or PostgreSQL version in the specification | PostgreSQL 18.6 in CI, **provisional** (A1) | Not silently assumed | Phase 23 |
| C11 | REQ-DB-003 depends on query usage that does not exist yet | Section 10's indexes only | No workload indexes invented | Each phase that adds queries, with REQ-PERF-004 query tests |
| C12 | `effective_date`: section 12 says every authoritative object carries one; the section 16.1 Citation allows `null` | Nullable (A5) | The citation contract admits sources without one | Next specification revision |

## Correction to ADR 0003 (not edited retrospectively)

ADR 0003's activation table says `REDIS_URL`, `CORS_ALLOWED_ORIGINS` and
`RATE_LIMIT_ENABLED` become required in Phase 2. Phase 2, as approved, left them
optional:

- CORS is an allow-list that is empty by default, because there is no web client.
- Redis and rate limiting moved to Phase 4.

ADR 0003 was not updated at the time. It stays as written, and this record
supersedes that one line of its schedule.

The Phase 3 row of ADR 0003 (`DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`)
is implemented as written.

## Consequences

- The Phase 3 gate is met against a transcription of section 10 kept in
  `backend/tests/schema_spec/`. It is written from the specification, not from
  the models; the metadata tests and the migrated-database tests both compare
  against it.
- Any change to a decision above, and every conflict's resolution, is a
  specification change under section 0.5. The migrations that follow from it are
  new revisions, never edits to `0001`–`0007`.
- Account purge (Phase 4) cannot proceed for reviewer accounts until C1 is
  resolved.

## Addendum: the database test target guard (2026-10-11)

Appended under ADR 0001 (append-only): nothing above this section is edited. Added in
Phase 6 (commit 3, slice 8; uncommitted when this was written) alongside
`backend/tests/database/target_guard.py`. The guard, its unit tests and the CI change it
needs have not yet run in GitHub Actions. The full database suite has not been run under
the guard either: only the three Phase 6 Learn database test files have.

### Why

The fixtures in `backend/tests/database/conftest.py` migrate their target down to `base`
and up again, and some tests commit and then delete rows, so they wipe the target. The
foreign-table check under "Local test database" refuses a database that holds tables this
schema does not own. It would not stop a misconfigured `TEST_DATABASE_URL` that names an
empty or already-migrated development database. The guard runs first and rejects
configurations that do not meet the required test database name, loopback-host and
connection-argument rules. These checks do not prove that the database is disposable or
contains no valuable data.

### What the guard requires

The `test_database_url` fixture runs the guard after its existing presence and
`postgresql+asyncpg://` checks, and before the foreign-table check and any migration. The
database, auth, articles and content-read test packages all reuse that fixture, so the guard
covers every test that uses it. The guard judges the target asyncpg would actually connect
to. It computes the connection arguments offline with SQLAlchemy's `PGDialect_asyncpg`, and
does not read the URL path alone: that dialect merges query parameters over the path, so
`…/constitutionx_v3_test?database=other` would connect to `other`.

- **`TEST_DATABASE_URL`** must:
  - be set and parseable;
  - carry **no query string at all**;
  - resolve to exactly one database, host and port; a `dsn` argument, several hosts or
    ports, or a missing host is refused;
  - name exactly the database `constitutionx_v3_test` (case-sensitive);
  - point at a loopback host: `localhost` (in any case), or an IP address in the loopback
    range, such as `127.0.0.1` or `::1`.
- **`DATABASE_URL`** must be set separately, either in the environment or in the
  git-ignored `backend/.env`. It must resolve unambiguously to one database, host and
  port, and its **effective** database must not be `constitutionx_v3_test`. Query
  parameters are allowed on it but judged by their effect: an override that lands on the
  test database is refused, and an override away from it is accepted. The guard compares
  database names only. A `DATABASE_URL` that names `constitutionx_v3_test` on any host is
  refused.
- The same rules apply locally and in CI. No environment marker, such as `CI` or
  `GITHUB_ACTIONS`, relaxes them.
- Problem messages name the rule that was broken. They never repeat a URL, user, password,
  host, port or database name taken from the configuration.

### Local setup now fails closed

This supersedes two points of the setup guidance under "Local test database". Everything
else there still applies: create the role and the two databases, keep the test database
new and empty, keep both URLs out of tracked files, and percent-encode reserved password
characters.

1. The test database name `constitutionx_v3_test` is now **required**, not just the name
   in the example. A `TEST_DATABASE_URL` naming any other database, including the legacy
   `constitutionx_test`, is refused.
2. **`DATABASE_URL` must now be configured even to run only the tests,** and must name a
   different database. It is read for the comparison and never connected to by the guard.

Missing, unparseable, ambiguous or non-compliant configuration stops the run. Every test
that uses the fixture errors with `Refusing to touch the database: <rule>`, and nothing is
migrated or deleted. None of these tests is skipped (REQ-CI-002, P3-D14 / A6). Locally,
in the shell or the git-ignored `backend/.env`:

- `DATABASE_URL`: a `postgresql+asyncpg://` URL for the application database, such as
  `constitutionx_dev`, so never `constitutionx_v3_test`.
- `TEST_DATABASE_URL`: a `postgresql+asyncpg://` URL with no query string, a loopback host
  and the database `constitutionx_v3_test`.

### CI

The backend job's PostgreSQL service now creates `constitutionx_v3_test`: `POSTGRES_DB`,
the `pg_isready` health check and `TEST_DATABASE_URL` all name it. It is still a throwaway
container with trust authentication (P3-D13). The job also sets a placeholder
`DATABASE_URL`, like the build job's (see `.github/workflows/ci.yml`), on the loopback
address and port 9.
It names a different effective database (`unused`), which is what the guard's comparison
needs. Port 9, the discard port, is intended to make it unusable as an application
connection target. The guard itself does not connect to `DATABASE_URL`: it only parses
it. Neither the port choice nor the guard guarantees that other code in the job cannot
attempt a connection to it. The placeholder does not make CI's database safer or show
that any application database exists. Configuration tests that need `DATABASE_URL` unset
clear it themselves. The Commit 3 workflow, including this placeholder and the database
rename, has not yet been validated by a GitHub Actions run.

### Limits

- **Scope.** The guard protects this test suite only, meaning the tests that use the
  `test_database_url` fixture. It does not protect application commands or scripts such as
  the loaders and validators, which connect to whatever URL they are given.
- **Driver.** It models SQLAlchemy's asyncpg dialect only. It does not prove that every
  other URL parser or driver would resolve the same URL to the same target.
- **Unix sockets** are not supported. No socket configuration is documented for the
  project, so a socket path given as the host is refused as not loopback. A missing host is
  refused too, because asyncpg would otherwise take it from the environment.
- **`localhost`** is accepted by name, without DNS resolution. It is trusted to be
  loopback on a developer machine and a CI runner; other host names are never resolved and
  are always refused.
- The guard checks names, not contents. The foreign-table and unknown-revision check above
  still runs after it.

## Addendum: `answer.given_answer` contract (2026-10-12)

Appended under ADR 0001 (append-only): nothing above this section is edited. Recorded in
Phase 6 with migration 0008 and spec v3.4; the decisions are in ADR 0014.

- **C3 is resolved for the gradable question types only.** Spec v3.4 §11 gives
  `answer.given_answer` the model `GivenAnswer`: `{"option_ids": [...]}` (non-empty, unique,
  sorted) for `mcq` and `scenario`, `{"boolean": b}` for `true_false`. The column is no
  longer fail-closed; it is validated like every other JSONB column, and CI stage 12 checks
  stored values against the model. REQ-JSN-001 now holds for all 22 JSONB columns
  (0008 adds `answer.correct_answer_snapshot`, bound to `CorrectAnswer`).
- **Not resolved:** the shape of a given answer for the `*_match` types (§11 does not say
  which options are left and which right), and for `visual_interpretation`,
  `video_interpretation` and `role_play_decision`, whose modules are not built. A quiz
  containing any of these types is still not served. `A4`'s fail-closed type
  (`UnspecifiedJSONB`) remains available for any future unspecified column.
- Every other conflict in this record (C1, C2, C4 to C12) is unchanged.
