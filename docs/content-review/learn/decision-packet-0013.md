# Decision packet: migrations 0012 and 0013 (approved and applied 28 Oct 2026)

**Outcome.** The owner approved this packet on 28 Oct (decision D1, quoted in [owner-decisions.md](../owner-decisions.md)). It was applied that day with the procedure below:
- backup SHA-256 `9cfbd352578ab97e57f705596827c7469f77eb9a95205bce777df36d91d54b7e`, restore-tested;
- the upgrade and loaders were rehearsed on the restored copy first;
- after the upgrade, all 46 existing table fingerprints were unchanged.

The effects matched this packet. The demo database is at **0013**, with the new content loaded as drafts. The text below is the packet as approved.

Written 28 Oct 2026; replaces the 27 Oct version.
- At the time of writing: not approved, and not applied to `constitutionx_demo`. Checked read-only on 28 Oct: the demo database was at revision **0011**.
- Approving this packet does not approve any content.
- Content decisions are recorded only through `scripts/record_owner_decision.py`.

**Correction to the 27 Oct version.** It said the demo serves 37 reviewed Articles (30 from Part III, 7 from Part V). That was wrong:
- Part V Articles 52, 53 and 74–78 were never reviewed; they are pending owner decision A, and they are not in the demo database;
- the demo serves **30 verified Articles, all from Part III**.

## Current state

| | Value |
|---|---|
| Demo revision | `0011` |
| Demo Article rows | 30, all Part III, all `verified` |
| Pending in the chain | `0012` (video progress ordering), then `0013` (whole-Constitution Learn) |
| Tested on | the guarded test database only (`constitutionx_v3_test`) |

## 0012: exact change

- Adds two nullable columns to `video_progress`: `last_session_at TIMESTAMPTZ` and `last_report_seq INTEGER`.
- No existing value changes. Existing rows get NULL, and their next report applies.
- The code using them sits behind `VIDEO_PROGRESS_SESSIONS`, which is off by default.
- **Downgrade** drops the two columns. Only ordering metadata is lost; no position, watched time or completion.

## 0013: exact change (amended 28 Oct, before any approval)

`0013` has never run outside the test database. It was amended on 28 Oct to carry the new Learn work, rather than adding a third pending migration.

| Object | Change |
|---|---|
| `content_type` enum | adds `constitution_node`, `article_explanation` and `node_explanation` (`ADD VALUE IF NOT EXISTS`) |
| `constitution_node` (new) | Preamble, Parts, Chapters, sub-headings, Schedules, Schedule parts, Appendices.<br>Columns: `source_id`, `key`, `kind`, `ident`, `title`, `contents_title`, `parent_id`, `order_index`, `legal_status`, `official_text`, `layout`, `indents` JSONB, `structure` JSONB, `source_pages` JSONB, `notes` JSONB, `text_sha256`, governance and supersession columns.<br>Checks: `kind`, `legal_status`, `layout ∈ {paragraphs, lines, structured}`, `text_sha256` format.<br>Indexes: partial unique `(source_id, key) WHERE superseded_by_id IS NULL`; index on `parent_id`. |
| `article_source_detail` (new) | One row per Article: `article_id` (unique), `node_id`, `order_index`, `legal_status`, `contents_title`, `body_title`, `layout`, `indents`, `structure`, `source_pages`, `notes`, `text_sha256`, `extractor_version`.<br>Index on `order_index`. |
| `article_explanation` (new) | Versioned explanation per Article: `article_id`, `language`, `version`, `body` JSONB, `body_sha256`, `source_id`, governance and supersession columns.<br>Unique `(article_id, language, version)`. |
| `constitution_node_explanation` (new) | The same for the Preamble, Schedules and Schedule parts, keyed by `node_id`. |
| Foreign keys | All `ON DELETE RESTRICT` (to `content_source`, `user`, `article`, `constitution_node`). |
| Existing tables and rows | **Unchanged.** No column, constraint or row of any existing table is touched. |

## Dependencies

- 0013 follows 0012 in the chain, but uses nothing 0012 adds.
- Recommendation: keep the tested sequence and apply 0012, then 0013.
- If 0012 were refused, 0013 would have to be re-parented onto 0011 and re-tested. That is not proposed.

## Compatibility with the running app and backend

- **Until 0013 is applied,** the Constitution endpoints have no tables. The app shows its unavailable state for Learn → Constitution. Every other module is unaffected.
- **After 0013 with drafts loaded,** the demo serves only verified rows:
  - the 30 Part III Articles, in the new reader, with Part headings built from the Articles;
  - nothing else until it is reviewed: no Schedules, no Preamble, no explanations.
- **Existing app installs:** the new app build reads the new fields. Older builds never call the new endpoints.

## Locking and interruption

All operations are fast catalogue changes; no table is rewritten.
- `ALTER TYPE … ADD VALUE` and the 0012 column additions (nullable, no default) take brief exclusive locks; for 0012 that lock is on `video_progress`.
- `CREATE TABLE` with foreign keys briefly locks the referenced tables (`content_source`, `user`, `article`) against writes while the constraints are added.
- Expected interruption: under a second on the demo's data size.
- Recommended: run with the backend stopped, about one minute in total including checks.

## Procedure, after approval

1. Confirm the target is `constitutionx_demo` at revision 0011.
2. Back up with `pg_dump -Fc` into `C:\Users\Dell\.constitutionx\backups` (private, user-only). Check it with `pg_restore --list`, record its SHA-256, and test a restore into the disposable test database.
3. Fingerprint every existing table: row counts and per-table checksums.
4. `alembic upgrade 0013`. This applies 0012 then 0013.
5. Check that every existing fingerprint is unchanged, and that sign-in, modules, Articles, progress, bookmarks and XP still work.
6. `python -m scripts.constitution.load --dry-run`, then without `--dry-run`. Expected: 118 units and 476 Articles inserted as drafts, 30 unchanged, 0 conflicts.
7. `python -m scripts.constitution.explanations load`: 498 drafts inserted (472 Articles, 26 units).
8. Run both loaders again with `--expect-no-changes`.

Nothing becomes visible to users in steps 6 and 7. Each item is served only after its own review.

## Rollback and its limits

- `alembic downgrade 0011` drops the four new tables with every row in them, including any reviewed explanation, and the two video progress columns.
- The three enum values remain, because PostgreSQL cannot drop them. They are unused and harmless.
- Bookmarks of type `constitution_node`, and `content_review` rows for the new types, refer by id without a foreign key. The procedure deletes those bookmarks first, and keeps the review rows as history.
- Article draft rows inserted by the loader stay after a downgrade. They are drafts and are never served.
- Anything changed after the upgrade can be recovered only from the step-2 backup.

## How user data, progress, bookmarks and XP are preserved

- No existing table changes, and loaders never update a stored Article. The 30 verified Article rows keep their ids, text, status and `updated_at`, so progress items, bookmarks and XP events pointing at them still resolve.
- Test evidence: `test_the_whole_corpus_loads_as_drafts_and_leaves_reviewed_rows_alone` compares id, text and `updated_at` before and after, and `test_on_delete` covers user deletion.

## Evidence (test database only)

- **Backend gate on 27 Oct:** 3,474 passed, before the 28 Oct changes. The 28 Oct focused tests and the final gate are reported in the session report.
- **Migration cycle and schema contract** for the amended 0013: 50 tables, 36 JSONB columns.
- **Whole-corpus reconciliation on 28 Oct,** in the isolated test environment, verified by the TEST FIXTURE user only (its notes say "not a content review"). 0 problems across 624 entries:
  - texts, titles, order and neighbours;
  - the 11 reading layouts and the Article 320 source-gap record;
  - 472 Article and 26 unit explanations;
  - search;
  - idempotent bookmarks;
  - a 2.9 MB offline pack.
