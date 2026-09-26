# Phase 3 — PostgreSQL + Alembic: evidence

**Exit gate (§42):** "All §10 tables migrated; upgrade and downgrade clean on a fresh DB."

| | |
|---|---|
| Branch | `feature/p03-postgresql-alembic` |
| Base | `53bf9b4` (`develop`, Phase 2 merge) |
| Recorded | 2026-09-26 |
| Specification | `docs/purpose.md` unchanged — sha256 `bbf66dfda942f006e2ca132a7d5c3c7d1d2808e5412c6d305818b3e72dc3dd54` |
| Decisions | [ADR 0010](../../adr/0010-phase3-schema-decisions.md): P3-D1–D21, A1–A6, open conflicts C1–C12 |
| Dependencies added | `sqlalchemy[asyncio]==2.0.54`, `alembic==1.20.0`, `asyncpg==0.31.0` (P3-D1). No other dependency; no SDK upgrade |
| PostgreSQL | 18.6 locally and in CI — **PROVISIONAL**, not a deployment target (A1, C10) |

## Exit gate

| Gate item | Result | Evidence |
|---|---|---|
| All 39 §10 tables migrated | **Met** | `test_schema_contract.py::test_all_39_section_10_tables_exist`; the migrated schema matches the §10 transcription in every table, column, type, nullability, default, FK action, unique, check and index (199 checks) |
| Upgrade and downgrade clean on a fresh DB | **Met** | `test_migrations.py` (round trip; revision-by-revision walk up and down; "clean" = 0 tables, 0 enum types, no `citext`), and the CLI run below |
| Models and migrations in sync | **Met** | `alembic check`: "No new upgrade operations detected" |
| CI stages 11 and 12 are real gates | **Met** | `.github/workflows/ci.yml` `data-gates` job; ADR 0002 guards replaced, not loosened |

## Migration status

Seven revisions, a single linear chain starting at revision 1 (REQ-GRN-004):

| Revision | §10 | Tables | Enum types created |
|---|---|---|---|
| `0001` | 10.1 identity, progress, gamification | 9 | 4, plus the `citext` extension |
| `0002` | 10.2 content, provenance, review | 8 | 4 |
| `0003` | 10.3 diagrams | 3 | 1 |
| `0004` | 10.4 video | 4 | 2 |
| `0005` | 10.5 Scenario Engine | 4 | 2 |
| `0006` | 10.6 Role Play | 7 | 2 |
| `0007` | 10.7 Quiz | 4 | 3 |
| **Total** | | **39** | **18** |

CI stages 11 and 12, run locally exactly as the workflow runs them (the `alembic`
CLI and `scripts/validate_seed.py`), against an empty PostgreSQL 18.6 database:

```
$ alembic upgrade head            exit=0
$ alembic downgrade base          exit=0   0007 -> 0006 -> 0005 -> 0004 -> 0003 -> 0002 -> 0001 -> base
$ alembic upgrade head            exit=0   base -> 0001 -> 0002 -> 0003 -> 0004 -> 0005 -> 0006 -> 0007
$ alembic check                   exit=0   No new upgrade operations detected.
$ python scripts/validate_seed.py exit=0
    REQ-RULE-005 scenario_rule citations: 0 rows checked
    REQ-RP-001 decision_outcome.next_node_id in the same scenario: 0 rows checked
    REQ-A11Y-004 visual_node.text_alternative non-blank: 0 rows checked
    §11 JSONB values valid against their models: 0 rows checked
    OK: no violations
```

Each step took 1.0–1.4 s. Phase 3 ships **no seed content**, so stage 12 checks
0 rows. It does not verify content yet; it proves that the validator runs. Fixture
tests prove every check it makes, with one valid and one invalid row each.

## The 39 tables

The migrated database is compared with `backend/tests/schema_spec/`. That file
is a transcription of §10 and the ADR 0010 decisions, written from the
specification and **not** from the models. The metadata tests compare it with
the models, and the database tests compare it with what PostgreSQL built.

| Check | Models (`test_db_metadata.py`) | Migrated DB (`test_schema_contract.py`) |
|---|---|---|
| Exactly the 39 §10 tables | ✓ | ✓ |
| `id` UUID PK `gen_random_uuid()`; `created_at` / `updated_at` `NOT NULL DEFAULT now()` | ✓ | ✓ |
| Every column, type and nullability (option B, A2, A5, C4) | ✓ | ✓ |
| Defaults exactly where §10 gives one — none on `verification_status` (A5-iv) | — | ✓ |
| Every FK and its `ON DELETE` (P3-D9, P3-D4) | ✓ (also: every FK declares one, REQ-DB-002) | ✓ |
| §10 unique and check constraints, and no others | ✓ | ✓ |
| §10 indexes and no others (P3-D16) | ✓ | ✓ |
| 18 enum types; `content_type` values, without Role Play (A3); `verification_status` = §12 | ✓ | ✓ |
| No `bytea` column (REQ-VID-002) | ✓ | ✓ |
| Constraint names deterministic, unique, ≤ 63 characters | ✓ | via `alembic check` |

## JSONB — REQ-JSN-001 satisfied for 20 of 21 columns

| | |
|---|---|
| §10 JSONB columns | 21 |
| Bound to a strict §11 model (`ValidatedJSONB`) | **20** — 17 models |
| Without a §11 contract | **1** — `answer.given_answer`: fails closed; every non-null write raises (C3, A4) |

Validation is strict: unknown keys, missing keys, cross-type values (`"7"` for
an int, `2.0` for an int, a bool for an int, an int for a string), bad UUIDs and
dates, and values outside an enumerated set all raise, and are never coerced
(REQ-JSN-002). JSON has one number type, so a JSON integer is accepted where §11
says `float`. Python `None` is stored as SQL `NULL`.

| Evidence | |
|---|---|
| `test_jsonb_models.py` (76) | Every model: its §11 shape round-trips; an unknown key and every missing key are rejected; wrong types and out-of-set values raise |
| `test_jsonb_types.py` (17) | Bind/read processing; canonical storage; the fail-closed column refuses 6 kinds of value and accepts `NULL` |
| `test_jsonb_writes.py` (10) | Against PostgreSQL: an invalid write raises and nothing is stored; the deepest shape (`ScenarioResult`) round-trips; `given_answer` refuses a value |
| `test_seed_validator.py` | A JSONB value written raw, bypassing validation, is caught by stage 12, and so is any value in `given_answer` |

## ON DELETE verification (P3-D9, P3-D4)

The tests issue plain SQL `DELETE` statements, so what they exercise is
PostgreSQL's own foreign-key behaviour, not any ORM cascade.

| Behaviour | Test |
|---|---|
| Deleting a user removes every row keyed to them: all 11 tables with `user_id`, plus steps and answers through their parents (schema side of REQ-ACC-004 / REQ-ACC-007) | `test_deleting_a_user_removes_every_row_keyed_to_them` |
| …and leaves all content alone (REQ-ACC-005) | `test_deleting_a_user_leaves_content_alone` |
| A user referenced as a reviewer cannot be deleted (`RESTRICT`, **C1 unresolved**) | `test_a_reviewer_cannot_be_deleted` |
| Referenced content or source cannot be deleted | `test_referenced_content_cannot_be_deleted`, quiz / achievement / playing-session tests |
| Children go with their parent: diagram, video captions and transcripts, scenario rules and outcomes, questions | 5 tests |
| A node another outcome leads to cannot be deleted (`NO ACTION`) | `test_a_node_another_outcome_leads_to_cannot_be_deleted_alone` |
| A role-play tree deletes once its `next_node_id` links are cleared | `test_a_role_play_tree_deletes_once_its_links_are_cleared` |

**Correction found by testing.** The decision memo said that, with `NO ACTION`,
a whole role-play tree would delete in a single statement. PostgreSQL 18.6
refused that. It runs cascades as nested trigger queries, so the `NO ACTION`
check on a deleted node fired before the cascade two levels away had removed
the outcome linking to it. The approved rule (`NO ACTION`) is implemented
unchanged. Only the stated consequence was wrong, and it is corrected in ADR
0010 and in the model's documentation. Content is superseded, not deleted
(REQ-CNT-005), so this is not a product path.

## Readiness verification (P3-D19, P3-D21, REQ-OBS-005)

| Case | Result | Test |
|---|---|---|
| Database answers | `200`, `checks: [{"name": "database", "status": "up"}]` | `test_ready_when_the_database_answers` |
| Connection refused | `503 UPSTREAM_UNAVAILABLE`, `details: [{"field": "database", "issue": "down"}]` | `test_unreachable_database_is_503` |
| Login refused by the server (unknown role — refused under any auth method, including CI's trust auth) | same 503 | `test_rejected_login_is_503` |
| Server accepts but never answers | same 503, bounded by the 2 s timeout | `test_silent_database_times_out_to_503` |

The first CI run caught an environment dependency in this table: the CI service's
trust authentication accepts any password, so a *wrong password* was not refused
there. The test now uses a role that does not exist, which PostgreSQL refuses
under every authentication method.

In every failure case the response body contains no provider, driver, host,
port, database or user name, and the logs contain no DSN and no password. The
check's name is neutral (`database`), which closes the Phase 2 readiness-naming
finding. There is no global database exception mapper and no new endpoint.

## Verification

Run from `backend/` on Windows 11, Python 3.12.6, PostgreSQL 18.6.

| Check | Result |
|---|---|
| `python -m pytest --cov=app --cov-report=term` | **803 passed** (206 before Phase 3); coverage **99.67 %** (1690 statements, 144 branches). The only uncovered lines are three CLI-only paths in `migrations/env.py` (URL from settings, offline-mode refusal, CLI logging), which CI stage 11 and the CLI run above exercise |
| `ruff format --check .` / `ruff check .` | 81 files formatted / all checks passed |
| `mypy` (strict: `app`, `scripts`, `tests`) | no issues in 81 source files |
| `pip-audit --strict .` | No known vulnerabilities found |
| Each commit on its own (clean worktree; pytest, ruff, mypy) | `abd7e38` 221 · `afddd40` 314 · `04017f1` 419 · `7b0828e` 551 · `6fc5722` 803 passed; all clean |
| Secret scan (CI stage 4 logic + diff-wide key patterns) | clean. `backend/.env` is git-ignored and has never been committed. Test values are built at runtime, so no source line pairs a scanned variable name with a value |
| Spec integrity | `purpose.md` sha256 unchanged |
| Largest files | largest migration 413 lines; every module within the 500-line limit |
| Diff review | `git diff 53bf9b4` read in full; only the files listed below |

Tests per file: `test_db_metadata` 237 · `test_schema_contract` 199 · `test_jsonb_models` 76 ·
`test_logging` 70 · `test_errors` 40 · `test_config` 32 · `test_error_handling` 30 ·
`test_jsonb_types` 17 · `test_on_delete` 15 · `test_constraints` 14 · `test_security` 13 ·
`test_health` 11 · `test_jsonb_writes` 10 · `test_seed_validator` 10 · `test_pagination` 9 ·
`test_readiness` 7 · `test_readiness_db` 6 · `test_migrations` 4 · `test_deps` 3.

Database tests read `TEST_DATABASE_URL`, never `DATABASE_URL`. Without it they
**fail** and are never skipped (REQ-CI-002). The suite also refuses to migrate
any database that holds a table it does not own.

**CI:** the runs for the pushed branch are recorded in the pull request.

## Performance — REQ-PERF-005, §30.1

The harness is the same as in Phase 2: real uvicorn, 300 warm-up then 3000
sequential keep-alive requests per endpoint, all `200`, client and server on
the same host. Two interleaved rounds were run: `develop` (`53bf9b4`, no
database check) against this branch (with the check, local PostgreSQL 18.6).
Machine: Intel Core i5-1145G7, Windows 11 Pro.

| Endpoint | Build | Round 1 p50 / p95 / p99 | Round 2 p50 / p95 / p99 |
|---|---|---|---|
| `/health/live` | `develop` | 0.72 / 1.29 / 1.63 ms | 0.71 / 1.11 / 1.42 ms |
| `/health/live` | Phase 3 | 0.70 / 1.09 / 1.44 ms | 0.71 / 1.20 / 1.53 ms |
| `/health/ready` | `develop` | 0.90 / 1.40 / 1.80 ms | 0.91 / 1.35 / 1.74 ms |
| `/health/ready` | Phase 3 | 1.84 / 2.77 / 3.36 ms | 1.80 / 2.62 / 3.23 ms |

**Reading.** `/health/ready` is about 0.9 ms slower at p50 because it now makes
one real database round trip (`SELECT 1`) per call. That is the intended new
work, and its p95 of 2.8 ms is well inside the **≤ 300 ms** non-AI p95 budget.
`/health/live` is unchanged within noise. The server logs of both runs contain
no DSN and no password.

## Deviations from the decision memo, and why

| Memo | Implementation | Reason |
|---|---|---|
| Local role with `CREATEDB`; a throwaway database per round trip | No `CREATEDB`; freshness proven by `downgrade base` plus an empty-schema assertion | Avoids string-built `CREATE DATABASE` SQL (REQ-SEC-013); less privilege |
| Test database `constitutionx_test` | `constitutionx_v3_test`, new and empty | A legacy `constitutionx_test` already existed on the machine. It was not read or modified (REQ-GRN-003/006); the suite now refuses such a database |
| `NO ACTION` lets a whole tree delete in one statement | Refused by PostgreSQL; the tree deletes once links are cleared | See ON DELETE above; recorded in ADR 0010 |
| Readiness registration in `main.py` only | Each app instance owns its readiness registry on `app.state`; `core/deps.py` reads it from the request (`test_deps.py` updated) | The module-level registry would reject a second `database` registration when the app is built more than once |
| `pyproject.toml`: dependencies only | Also `mypy files` and `ruff src` / `known-first-party` gain `scripts` (a package now, `scripts/__init__.py`) | So stage 12's CLI is type-checked and importable by its tests |
| Migrations written by hand | Rendered from the verified metadata with Alembic's own renderer (tooling kept outside the repo), then reviewed and edited | Saved typing ~1800 lines. Review caught a generic-dialect rendering of boolean defaults as `0`, fixed at the generator; `citext` was added by hand |

## Security notes

- **No secret in the repository.** Both database URLs live only in the git-ignored
  `backend/.env`. CI uses trust-auth service containers, so no password exists
  in the workflow.
- **The engine** never echoes SQL and hides bound parameters. A readiness
  failure exposes nothing.
- **A local credential was partly exposed during setup.** A diagnostic printed
  part of the local development role's password into the session transcript,
  because the password in `backend/.env` was not URL-encoded. It was never in
  git. The password was rotated at once, and every later check printed only
  pass/fail values.

## Files changed (68)

| Group | Files |
|---|---|
| Created — application (33) | `app/db/{__init__,base,types,session,seed_validation}.py`, `app/db/models/{__init__,enums,identity,content,visual,video,scenario,role_play,quiz}.py`, `app/db/migrations/{env.py,script.py.mako}`, `app/db/migrations/versions/0001…0007` (7), `app/schemas/jsonb/{__init__,base,citation,content,gamification,media,quiz,role_play,scenario,visual}.py` |
| Created — tooling (3) | `backend/alembic.ini`, `backend/scripts/{__init__,validate_seed}.py` |
| Created — tests (17) | `tests/database/{__init__,conftest,factories,test_readiness_db,test_migrations,test_schema_contract,test_constraints,test_on_delete,test_jsonb_writes,test_seed_validator}.py`, `tests/schema_spec/{__init__,spec,identity_content,learning}.py`, `tests/unit/{test_db_metadata,test_jsonb_models,test_jsonb_types}.py` |
| Modified (9) | `backend/pyproject.toml`, `backend/.env.example`, `app/core/{config,deps}.py`, `app/main.py`, `tests/conftest.py`, `tests/unit/{test_config,test_deps}.py`, `.github/workflows/ci.yml` |
| Deleted (4) | `.gitkeep` in `app/db/models`, `app/db/migrations`, `app/schemas/jsonb`, `scripts` |
| Docs (2) | `docs/adr/0010-phase3-schema-decisions.md`, `docs/evidence/phase3/README.md` |

## Open conflicts and findings

The 12 specification conflicts are in ADR 0010 (C1–C12) and none is resolved.
Phase 2's 12 non-blocking findings stay recorded; #8 (readiness check names) is
closed by P3-D19.

New non-blocking findings from Phase 3:

1. `core/readiness.py`'s module-level `registry` is no longer used by the
   application, because each app now owns its registry. It was left in place
   because the file is outside Phase 3's scope. It is dead code to remove in a
   cleanup change.
2. Phase 2 finding #11 (a stale "cause is logged" comment in `core/readiness.py`)
   still applies. A failed database check is reported `down` and not logged.
3. REQ-JSN-001's Dart counterparts are deferred to each serving phase (ADR 0010, P3-D11).
4. No endpoint uses `get_db_session` yet; it is tested through a probe route only
   (P3-D15).
