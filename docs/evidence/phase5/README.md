# Phase 5 — content APIs and the Articles explorer: evidence

This file records gate **G5 (performance)** of ADR 0012. The other Phase 5 gates
(G1–G4) and the close (G6) are recorded when Phase 5 closes. Everything here was
measured on `2bf7701`.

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
