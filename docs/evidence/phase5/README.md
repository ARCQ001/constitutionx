# Phase 5 — content APIs and the Articles explorer: evidence

This file records the Phase 5 exit gates of ADR 0012. G5 (performance) was recorded
first, measured on `2bf7701` (from "Summary (G5)" to "Deviations"). G1–G4, the
device captures, accessibility and the open development sessions were added for G6,
checked on `4470f6d` (from "G1 — API" onwards).

## Summary (G5)

| Item | Budget | Result |
|---|---|---|
| Sign-in → Articles: route push to the first painted destination frame (OA3) | ≤ 400 ms over several runs | **Met.** 6 valid runs of 6; median 66.9 ms, worst 123.2 ms |
| No blank frame painted at non-zero opacity (Option A, OA3) | never blank | **Met.** None in any run |
| ADR 0008 step 2: a skeleton in the first frame after the transition | observed | **Met.** The first painted frame showed the skeleton in 6 of 6 runs |
| ADR 0011 carry-over | step 2 under real network time; step 1 re-measured to first paint | **Met** |
| `GET /articles`, p95 at 8 concurrent | ≤ 300 ms | **Met.** 65.16 ms |
| `GET /articles/{id}`, p95 at 8 concurrent | ≤ 300 ms | **Met.** 39.02 ms |
| Largest response | ≤ 512 KB (524,288 bytes) | **Met.** 8,364 bytes |

## Environment

| | Backend | Device |
|---|---|---|
| Hardware | Intel Core i5-1145G7, 8 logical CPUs, Windows 11 | Xiaomi POCO M4 Pro (`2201117PI`) — the Phase 1 and Phase 4 device |
| Software | Python 3.12.6; PostgreSQL 18.6 (local); Redis 8.10.2 (WSL2) | Android 13 (API 33), MIUI V816 (`V816.0.2.0.TKEINXM`), 1080×2400 at density 440 overridden to 384, 90 Hz (peak 90, user setting 90) |
| State | — | Animation scales 1.0 / 1.0 / 1.0, font scale 1.0, dark mode; charging on AC, battery 66%, 34.1 °C; thermal status 0; load average about 15.6; awake and unlocked |

The phone was on the PC's hotspot network (`192.168.137.x`) and reached the
development backend at `192.168.43.247:8000`; `GET /api/v1/health/ready` from the
phone returned 200 before the run. The app was a profile build of `2bf7701`
(Flutter 3.41.6, app 1.0.0+1) with `APP_ENV=development` and
`API_BASE_URL=http://192.168.43.247:8000`, against the development database holding
the 30 verified Part III Articles.

## Device measurement (G5)

**Method** (the Phase 4 protocol family, OA11). A NOT-FOR-MERGE `integration_test`
harness adapted from Stage 11, never committed: copied into `mobile/` for one
`flutter drive --profile` run and deleted straight after. Vsync-paced frames, driven
in-process (MIUI blocks adb input). Six sign-ins with a dedicated development
account, 14 s apart for the sign-in limit, signing out between runs. For every frame
the harness recorded whether the Articles route was built (offstage included),
whether it was onstage, its effective opacity (the product of every opacity above it,
the page transition's fades included) and what it showed. **OA3 time:** from the
vsync start of the frame in which the Articles route is first built to the raster
finish of the first frame that is onstage, at opacity above 0, and showing the
skeleton or the list. A run counts only if sign-in succeeds, page 1 holds 20
Articles, no error or empty state appears, animations are enabled and every timing
is present. One session, 2026-10-05 14:46–14:50 IST.

`instrumented/transition_runs.json` (every frame of every run) and
`instrumented/transition_summary.json`:

| Run | Push frame | First painted frame | Shows | Opacity | Skeleton frames | OA3 | Push → list painted |
|---|---:|---:|---|---:|---:|---:|---:|
| 1 | 709 | 710 | skeleton | 0.165 | 2 | 123.2 ms | 230.8 ms |
| 2 | 2206 | 2207 | skeleton | 0.066 | 2 | 44.9 ms | 90.9 ms |
| 3 | 3717 | 3718 | skeleton | 0.099 | 2 | 86.2 ms | 217.3 ms |
| 4 | 5211 | 5212 | skeleton | 0.099 | 3 | 78.3 ms | 172.7 ms |
| 5 | 6710 | 6711 | skeleton | 0.099 | 1 | 55.5 ms | 82.3 ms |
| 6 | 8224 | 8225 | skeleton | 0.099 | 2 | 52.4 ms | 119.6 ms |

Median 66.9 ms and worst 123.2 ms (the harness's figures); the mean of the six is
73.4 ms. Six runs attempted, six valid, none invalid. No frame was painted blank at
non-zero opacity.

- **ADR 0008 step 2:** observed. The first painted Articles frame showed the
  layout-matched skeleton in every run.
- **ADR 0011 carry-over:** Articles loaded through the real repository over the LAN
  backend; the list painted 82–231 ms after the push, after 1–3 painted skeleton
  frames, so step 2 was observed while the repository took real network time. Step 1
  is re-measured to first paint (OA3).
- **Observed, not a gate:** in every run the first onstage Articles frame was already
  painted at non-zero opacity, so the OA3 time equals the time to the first onstage
  content frame (Phase 4's boundary).
- In-app values recorded by the harness: animations enabled, semantics on, text
  scale 1.0, dark, 90 Hz.

## Backend measurement (G5)

**Method** (the Phase 4 method, as applied to Articles at the Articles API step).
The harness is kept outside the repository. Endpoints ran in-process through the full
middleware stack (httpx `ASGITransport`), with rate limiting on, against the test
database and the suite-owned Redis database, both emptied before and after. Requests
rotated over 40 synthetic users, each signed in from its own peer address, so every
limit ran but none refused; Redis was flushed between concurrency levels. 30 warm-up
requests, then 300 timed samples per workload at 1, 8 and 16 concurrent. Figures are
client-observed, an upper bound on server time. Gate: p95 at 8 concurrent ≤ 300 ms; 1
and 16 concurrent are reported, not gated. Under the owner's Option B, the test
database held the **30 committed, verified Part III records** (number, title and
official text exactly as committed) instead of synthetic filler. Finished 2026-10-05
09:28:34 UTC.

| Workload | c1 p95 | c8 p50 / p95 / p99 | c16 p95 | Response |
|---|---:|---:|---:|---:|
| `GET /articles` (page 1, size 20) | 8.59 | 45.98 / **65.16** / 228.20 | 134.98 | 5,487 B |
| `GET /articles?page_size=100` | 8.95 | 46.74 / **59.69** / 103.01 | 141.40 | 8,364 B |
| `GET /articles?number=21A` | 8.83 | 45.13 / **52.75** / 70.50 | 156.30 | 309 B |
| `GET /articles/{id}` (Article 21A) | 6.91 | 34.31 / **39.02** / 42.17 | 104.19 | 957 B |

All times in ms. Every gated c8 p95 is within 300 ms; the worst is 65.16 ms. All 30
detail responses were also sized: largest 5,717 bytes (Article 22), smallest 826
bytes, all within 512 KB; in all 30 the returned official text was identical to the
committed text. The largest response measured is 8,364 bytes
(`GET /articles?page_size=100`).

The timed detail workload is Article 21A, the same Article as the Articles API step's
run; with real content it is small (957 bytes). The largest detail, Article 22, was
sized but not timed.

## Privacy, security and cleanup

- **The device account** is a dedicated development account, created through the
  normal `POST /auth/register` (201) in the development database only. The owner stored its password in Windows
  Credential Manager; it was read into memory only, and never printed, logged or
  written. As in Phase 4 it reached the profile build as a dart-define; the seven
  build files that held it were deleted after the run, and a rescan of everything
  written during the run found none. The app was removed from the phone (no package,
  no data directory).
- **Not committed:** the device harness and its driver, and the backend harness.
- **Databases:** the backend measurement used only the test database and the
  suite-owned Redis database. Afterwards the test database held 0 Articles, 0 content
  sources and 0 performance users, and Redis only its ownership marker; the
  development database was not touched by it. The device runs used the development
  database only through the app's normal API (sign-in and sign-out); no content was
  changed.
- **The repository** stayed clean at `2bf7701` throughout.

## Deviations

- **The phone's network:** it joined the PC's hotspot (`192.168.137.x`) rather than
  the Ethernet LAN. The selected address `192.168.43.247` was reachable from it
  (health 200) and was used.
- **The development backend's first start failed** for three missing non-secret
  settings (`APP_ENV`, `LOG_LEVEL`, `API_BASE_PATH`). They were passed as process
  variables from `.env.example`, as in Stage 11; `.env` was neither opened nor edited.
- **`adb uninstall` returned `DELETE_FAILED_INTERNAL_ERROR`:** the package was already
  absent (no path, no user, no data); `flutter drive` had removed it at the end of the
  run.
- **The timed detail workload** stayed on Article 21A (above).

## G1 — API

The eight endpoints (`GET /articles`, `/cases`, `/institutions`, `/concepts` and their
`/{id}` details) meet the §9.8 contract. Each ADR 0012 clause and the tests that prove it
(`backend/tests/articles/`, `backend/tests/content_reads/`):

| Clause | Tests |
|---|---|
| Success | `test_a_page_is_the_list_projection_in_the_envelope`, `test_the_detail_is_every_field_but_the_reviewer_with_its_source` (Articles and the other three) |
| 404 | `test_an_absent_article_is_not_found`, `test_an_absent_row_is_not_found` |
| Pagination bounds | `test_pages_are_bounded_and_say_whether_more_follow`, `test_out_of_range_paging_is_400`, `test_the_largest_page_is_100` |
| Invalid filter and sort | `test_a_value_outside_the_allow_list_is_400_and_never_echoed`, `test_a_sort_outside_the_allow_list_is_400_and_never_echoed`, `test_a_year_that_is_not_a_storable_integer_is_400` |
| Unknown parameter | `test_an_unknown_parameter_is_400_named_by_location_only`, `test_a_filter_the_resource_lacks_is_an_unknown_parameter` |
| 401 without a token | `test_a_request_without_a_valid_session_is_401`, `test_without_a_session_even_a_malformed_id_is_401` |
| Rate limit | `test_300_reads_a_minute_across_list_and_detail_then_429`, `test_one_bucket_of_300_a_minute_spans_every_content_read`, `test_the_limit_is_per_user` |
| Verified-only serving | `test_only_verified_unsuperseded_articles_are_served`, `test_an_unserved_article_is_not_found_like_an_absent_one`, `test_a_verified_but_superseded_article_is_not_found`, `test_an_unverified_row_is_not_found_like_an_absent_one` |
| No heavy fields in lists | `test_a_page_costs_the_same_statements_whatever_its_size` (both list suites: the page query selects no heavy field, such as `official_text` or `key_points`) |
| No N+1 (REQ-PERF-004) | `test_a_page_costs_the_same_statements_whatever_its_size` (both list suites), `test_a_detail_is_one_statement_after_the_session` |
| Injection on every filter | `test_a_value_outside_the_allow_list_is_400_and_never_echoed` (the `part-injection` and `number-injection` cases) and the list suites' sort and filter cases |
| No stack trace in a 500 | `test_a_crash_is_500_with_no_stack_trace` (list and detail; added for G6, `75ef1ff`), with the app-wide crash tests in `backend/tests/integration/test_error_handling.py` |

Backend suite at `75ef1ff`: 2,180 tests passed; coverage 99.89% (floor 80%). The domain
gate (7b) is not yet active: `app/domain/` holds no code until Phase 13.

## G2 — Data

- `backend/data/processed/part_iii_articles.jsonl` and `manifest.json` are committed
  (`6b6d1af`). A local `--verify` run reported the extraction byte-identical, recorded in
  `6b6d1af` and `f9ae65b`;
  `test_output_is_byte_identical_across_runs_and_described_by_the_manifest` proves the
  determinism.
- All 30 numbers, and only those, in order: `test_exactly_the_30_part_iii_records_in_order`
  (so there is no 731D or 132A) and `test_wrong_numbers_or_omissions_are_refused`.
- The REQ-CNT-010 grammar is valid: `backend/tests/unit/test_part_iii_rules.py` (20 tests).
- The loader is idempotent and never overwrites a verified row:
  `test_load_is_idempotent_and_validates`, `test_a_verified_row_is_never_overwritten`,
  `test_an_identical_verified_row_is_left_alone`.
- CI stages 11 and 12 load and validate the file: `load_part_iii --dry-run`, the load,
  `--expect-no-changes`, `apply_part_iii_reviews --check`, `validate_part_iii`,
  `part_iii_review_sheet --check` and `validate_seed.py`.

## G3 — Verification

The review ledger (`backend/data/processed/reviews/part_iii.jsonl`, `76f1d83`) holds 30
decisions, all approved, each bound to the extracted text's fingerprint; there are no
rejections. Checks run on 2026-10-10 at `4470f6d`: `--check` reads only the ledger and
the committed extraction, with no database access; the other three ran against the
development database, each in a `SET TRANSACTION READ ONLY` session:

| Command | Result |
|---|---|
| `python -m scripts.apply_part_iii_reviews --check` | `ledger decisions: 30; problems: 0` |
| `python -m scripts.apply_part_iii_reviews --dry-run` | `decisions to apply: 0`, `already applied: 30`, `problems: 0`, "Dry run: nothing written." |
| `python -m scripts.validate_part_iii` | `OK: Part III content valid`: every verified Article has an approved `content_review` by its reviewer, bound to its text fingerprint |
| A counts-only query (not committed) | verified Articles 30; approved `content_review` rows for Articles 30; distinct reviewers 1; rejections 0 |

The owner is the named Content Reviewer (OA1). Part III is loaded and verified in the
development database only; staging and production are not loaded.

## G4 — Mobile

- The repository swap and deletion of the empty repository (`0aa158b`); pagination on the
  server's `has_next`, with the next page at 70% depth (`260db89`); the official-text
  renderer (`301b6e7`); the detail screen, route and `notFound` action "Back to
  Articles" (`941f03c`); end-to-end and accessibility tests (`2bf7701`).
- The detail screen's four states: `mobile/test/widget/article_detail_screen_test.dart`.
  The route, Back and the not-found action end to end:
  `mobile/test/integration/article_detail_route_test.dart`.
- The renderer, in `mobile/test/widget/official_text_view_test.dart`: italics (Article
  15); notes after the rule, matched to their markers; and pending-amendment notes,
  `pending-amendment notes render as notes after the rule, each matched to its marker
  (Article 22)` (added for G6, `4470f6d`). All 30 committed texts parse, rebuild
  byte for byte and render line for line.
- Mobile suite at `4470f6d`: 504 tests passed; coverage 94.81% overall (floor 70%) and
  100% for domain and application (floor 80%). CI run 37944519040 is green in all six
  groups.

## Device captures

`captures/` holds three original screenshots of the profile build of `4470f6d` on the
POCO M4 Pro (Android 13, MIUI `V816.0.2.0.TKEINXM`, 1080×2400, 90 Hz, dark mode,
animation scales 1.0, font scale 1.0), taken on 2026-10-10 with
`adb exec-out screencap -p` while a NOT-FOR-MERGE in-process harness (never committed)
held each state. They show real API responses from the development backend on the LAN;
nothing was edited or combined.

| File | State | SHA-256 |
|---|---|---|
| `captures/articles-list.png` | The Articles list: verified Articles 12–19 in full, with Article 20 partly visible, each with its badge | `4a647ad44d1691e85ce68f53c9db7f30c2bbe00f9d8b259ee4cbea344e4a6895` |
| `captures/article-detail.png` | Article 21: the official text and the source provenance | `e4f03672a6455b68f8eb39ae3a58f87ed4eb4f6a8e87296e4bd41fb324c60212` |
| `captures/not-found.png` | A well-formed id the server does not serve (`404 ARTICLE_NOT_FOUND`): the message and "Back to Articles", which returned to the list in the same run | `39c48e5d0f38dc79328f52d7d0af1e35a611cf8af37202e29db52db3a2c851f7` |

The status bar shows another app's notification icon beside the clock, with no content;
the originals are kept as captured.

**No skeleton still.** Over the LAN the skeleton is on screen for about 1–3 frames, too
brief for a screenshot, and no delay is added to hold it (OA3). The skeleton is
evidenced instead by the G5 device frame log (`instrumented/transition_runs.json`: the
first painted frame showed the skeleton in 6 of 6 runs) and by the widget and
integration tests.

## Accessibility

- **Verified by tests** (`2bf7701`): the list and Article 15 meet flutter_test's
  contrast, touch-target and labelling guidelines in both themes; the error states keep
  labelled 48 dp actions, also at 200% text; the detail reads in order (back, reference,
  title, status, text and notes, source); a screen reader opens an Article from its row
  and uses "Back", "Try again" and "Back to Articles" through semantics.
- **Fixed for G6** (`eadd72f`): `AppButton`, `AppIconButton`, the tappable
  `AppChip` and a labelled `AppListTile` announced as buttons but offered no tap action;
  each now gives its semantics node the tap.
- **Open finding, not fixed:** an inert `AppChip` reads its label twice.
- ADR 0009's accepted limitation extends to Phase 5's new UI: no TalkBack walkthrough was
  performed, and no TalkBack result is claimed.

## Open development sessions

The dedicated development account used for the device runs has **two refresh-token
sessions that remain unrevoked and unexpired** in the development database:

- **Session A** expires on **2026-11-09** (UTC). Its raw token is unavailable: it existed
  only in a verification PowerShell process, now ended, whose logout failed.
- **Session B** expires on **2026-11-04** (UTC). Its raw token was held in the uninstalled
  test app's secure storage and is no longer retrievable; the G5 harness, following the
  Stage 11 pattern, stayed signed in after its last run.

`POST /auth/logout` revokes only the refresh-token family presented, and no supported
account-preserving "revoke all sessions" mechanism exists; account deletion would revoke
every session but end the account. Both sessions are therefore left to expire (owner
decision). The G5 evidence remains valid and does not depend on either session.

**For future device-test harnesses:** sign out explicitly at the end of every run,
including the final one, and verify that the logout succeeded before cleanup.
