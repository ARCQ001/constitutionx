# Phase 1 — physical-device evidence

Recorded 2026-09-10 and 2026-09-17. This file is also the Phase 1 performance baseline that
REQ-OBS-013 requires later phase gates to compare against.

## Device

| | |
|---|---|
| Model | Xiaomi POCO M4 Pro (`2201117PI`) |
| SoC / RAM | MediaTek Helio G96 (MT6781) / 6 GB |
| Display | 1080×2400, 440 dpi, **60 Hz** — so the 16.67 ms frame budget applies directly |
| OS | Android 13 (API 33), arm64-v8a, MIUI |
| Renderer | Impeller (Vulkan) |
| App | `com.constitutionx.app`, `targetSdkVersion=36` observed at runtime |

## Evidence classes — never mix these

| Folder | Build | What it proves |
|---|---|---|
| `shipped-binary/` | release / profile of committed code, `--dart-define=API_BASE_URL=https://api.constitutionx.invalid` with `APP_ENV=development` (10 Sep) or `APP_ENV=staging` (17 Sep, the CI Stage 13 command) | What a user actually gets |
| `debug-build/` | debug build of committed code, no overrides | The debug-only gallery, its entry point and labels |
| `instrumented-fixture/` | profile (timings) or debug (state captures) build driven by a NOT-FOR-MERGE integration test that overrides **only** the repository provider | Scroll frame timings, and the Loading / Success / Error states the shipped binary cannot reach. **Not the shipped binary.** |

The instrumented harness was never committed and lives outside the repository.
`lib/` was not modified for it.

## Measurements

### Shipped binary

| Metric | Result | Budget (§30.1) |
|---|---|---|
| Cold start, `am start -W` TotalTime, 6 runs, force-stop between | 455 / 396 / 402 / 386 / 389 / 358 ms — mean 398 ms | ≤ 3000 ms |
| Android `Displayed`, 3 runs | +395 / +400 / +403 ms | corroborates the above |
| `--trace-startup` time to first frame rasterized (profile) | 1209.1 ms | ≤ 3000 ms |
| `--trace-startup` framework init → first frame (profile) | 10.1 ms | — |

### Instrumented fixture (profile, 500 fixture rows, vsync-paced flings)

| Metric | Result | Budget (§30.1) |
|---|---|---|
| Frames captured | 74 build / 73 raster | — |
| Frame build avg / p90 / p99 / worst | 2.79 / 4.38 / 4.97 / 5.72 ms | ≤ 16.67 ms |
| Frame raster avg / p90 / p99 / worst | 6.70 / 11.12 / 13.61 / 13.68 ms | ≤ 16.67 ms |
| Missed build budget | 0 / 74 (0.00%) | < 1% |
| Missed raster budget | 0 / 73 (0.00%) | < 1% |

Raster has the least headroom (worst frame at 82% of budget). Watch it as images
and real content arrive.

A first run reported 57.78% missed build frames over only 45 frames. That run
used the binding's default frame policy with `pumpAndSettle`, which does not
pace frames to vsync, and is not valid evidence. Only the frame-policy and
pumping in the harness changed between runs; no product code changed.

`dumpsys gfxinfo` could not be used: it reported zero frames, and adb input
injection is blocked on this device (below), so no interaction reached the app
during that attempt.

## Session 2 — 2026-09-17

### Shipped binary: the Stage 13 build

Built with exactly the updated CI Stage 13 command
(`--dart-define=API_BASE_URL=https://api.constitutionx.invalid --dart-define=APP_ENV=staging`),
installed and launched: renders the Articles empty state rather than a black
screen (`shipped-binary/05-release-stage13-defines-staging.png`).

Cold start on this artifact, force-stop between runs: 2618 / 2276 / 2367 /
1679 ms (`Displayed` +1676 ms). Within the 3000 ms budget, but **not comparable
with the 10 Sep baseline**: the device was under heavy load (load average 31.6
on 8 cores, 1.9 GB RAM available, battery 43.0 °C, up 2 h 38 min), whereas the
baseline was taken on an idle, charging device. The 10 Sep numbers remain the
controlled baseline; these are a loaded-device observation, not a regression
finding. The first launch after install (7005 ms) includes one-time profile
installation and is not a cold-start measurement.

### Instrumented fixture: Loading, Success, Error

adb input injection is still blocked, so these were driven in-process by a
NOT-FOR-MERGE `integration_test` on the device (debug build) that replaces only
the repository binding, and captured with `adb exec-out screencap` — which does
not need INJECT_EVENTS. Fixture rows are "Fixture article N" and assert nothing
constitutional.

Captured in `instrumented-fixture/states/`: `loading-{light,dark}`,
`success-{light,dark}`, `error-{light,dark}`, `error-nonretryable-light`. All
ten on-device test cases passed their assertions, in two separate runs.

### Debug build: component gallery (partial)

Opened through the real app-bar entry point (an in-process tap, not adb), light
and dark. Verified on device: buttons (all variants, loading, disabled, icon),
text fields (helper, error), empty and error states, citation chips, overlay
triggers, nav bar.

**Not captured on device:** the "Cards, tiles, chips and badges" and "Progress
and skeletons" sections — the scroll step skipped them, and the re-run to
capture them stalled. The full-resolution gallery frames were deleted before a
replacement was secured, and that replacement run failed; only
`debug-build/gallery-contact-sheet-reduced-resolution.png` survives.

### Capture reliability

Of five on-device capture runs, two completed and three stalled at `loading`
until timeout: the debug app never connected back to the test runner. Stale
adb port forwards from earlier runs were present; clearing them and adding
`--no-dds` allowed one complete run, but the next run stalled again. Under
`--no-dds` the runner also reports one tool-side golden-listener error at load
time, which is not one of the test cases.

## Findings

### Release APK without `--dart-define` launches to a black screen

`main()` evaluates `AppConfig.fromEnvironment()` before `runApp`, and
`AppConfig` throws on an empty `API_BASE_URL`. The exception escapes `main`, no
frame is ever drawn, and in a release build nothing useful reaches logcat.
Evidence: `shipped-binary/00-blackscreen-release-without-dartdefine.png`.

**The fail-fast is intentional** — it is the documented client-side counterpart
of REQ-ENV-004, so a misconfigured build never talks to the wrong endpoint.

**It still needs a fix,** because nothing currently stops a misconfigured
artifact from passing as good: CI stage 13 runs `flutter build apk --release`
with no defines and goes green on exactly the binary that shows this black
screen. The smallest correct fix is for stage 13 to build with the required
defines, so the artifact CI verifies is one that launches.

**Fixed (approved 2026-09-17):** Stage 13 now passes placeholder defines
(staging, `https://api.constitutionx.invalid`). The fail-fast in `AppConfig` is
unchanged. Stage 13 still only builds the APK — it does not launch it — so a
launch is verified on a device, not in CI.

### Non-retryable error state offers no next action

`instrumented-fixture/states/error-nonretryable-light.png`: for a non-retryable
failure (here `authSessionExpired`) the Articles screen shows the message and
**no action at all**. REQ-UIX-010 requires "a retry or alternative action" and
REQ-ERR-003 "Every error state offers a next action". The widget test
`a non-retryable error offers no retry button` asserts only the absence of the
retry, so it does not catch this. Not reachable in the Phase 1 binary (its
repository never fails), and the right alternative for an expired session is
"Sign in", which needs Phase 4. Not fixed — awaiting a decision.

### Loading button spinner is barely visible in light theme

`AppButton` applies the disabled opacity while loading, so in light theme the
white spinner sits at 38% opacity on a pale fill (visible in the gallery contact
sheet). Dark theme is legible. Not fixed — awaiting a decision.

### adb input injection is blocked by MIUI

`adb shell input tap|swipe` fails with `SecurityException: ... INJECT_EVENTS`.
Unblocking needs Developer Options → "USB debugging (Security settings)". The
setting had not taken effect on 2026-09-10; after the device was reconnected on
2026-09-17 injection was still refused. It was checked once and not retried.
Anything that needs adb-driven input — including a literal TalkBack gesture
walkthrough, which also needs TalkBack enabled — remains outstanding. The
semantics trees in `shipped-binary/ui-tree.xml` and
`debug-build/ui-tree-debug.xml` are the accessibility evidence available.
