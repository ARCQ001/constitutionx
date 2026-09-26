# Phase 1 — physical-device evidence

## Phase 1 closure

**Closed on 2026-09-26 by explicit project-owner decision, with approved
governance exceptions.** `docs/purpose.md` has no waiver mechanism (§0.1, §0.5,
§40), so these are owner-approved exceptions recorded in ADRs — not items the
Definition of Done permits, and not PASS results. The specification is
unchanged.

| # | Approved exception | Record |
|---|---|---|
| 1 | `AppDiagramCanvas` deferred to Phase 7 | ADR 0005 |
| 2 | `AppVideoPlayer` deferred to Phase 8 | ADR 0005 |
| 3 | Non-retryable error next action (REQ-UIX-010, REQ-ERR-003) deferred to Phase 4 | ADR 0007 |
| 4 | Screen-transition performance verification deferred until the first real in-app navigation exists | ADR 0008 |
| 5 | Literal TalkBack walkthrough — accepted device-verification limitation (MIUI). **Remains NOT PASS** | ADR 0009 |
| 6 | GitHub branch protection (REQ-GIT-004) not enforced — repository/account constraint | ADR 0004 |

Everything else in the Phase 1 §40 matrix passed with the evidence below.

Recorded 2026-09-10, 2026-09-17, 2026-09-25 and 2026-09-26. This file is also the Phase 1 performance baseline that
REQ-OBS-013 requires later phase gates to compare against.

## Device

| | |
|---|---|
| Model | Xiaomi POCO M4 Pro (`2201117PI`) |
| SoC / RAM | MediaTek Helio G96 (MT6781) / 6 GB |
| Display | 1080×2400, **60 Hz** — so the 16.67 ms frame budget applies directly. Physical density 440 dpi; the display-size setting overrides it to **384 dpi**, so 1 dp = **2.4 px** for every px→dp conversion in this record (48 dp = 115 px) |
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

### Debug build: component gallery (partial on 17 Sep — completed 25 Sep)

On 17 Sep the "Cards, tiles, chips and badges" and "Progress and skeletons"
sections were skipped by the scroll step, and the full-resolution frames of
that run were deleted before a replacement was secured. The surviving reduced
sheet is kept as `debug-build/gallery/superseded/2026-09-17-pre-loading-fix-reduced.png`
— it is also the only device image of the pre-fix, dimmed loading button.

The gallery was re-captured in full on 25 Sep and again, after the code fixes,
on 26 Sep — see Session 4 for the current evidence.

### Capture reliability (17 Sep)

Of five on-device capture runs, two completed and three stalled at `loading`
until timeout: the debug app never connected back to the test runner. Stale
adb port forwards from earlier runs were present; clearing them and adding
`--no-dds` allowed one complete run, but the next run stalled again. Under
`--no-dds` the runner also reports one tool-side golden-listener error at load
time, which is not one of the test cases.

## Session 3 — 2026-09-25

### Debug build: loading button after the contrast fix — real device pixels

`AppButton` no longer dims itself while loading (only a genuinely disabled
button is dimmed). Each variant was rendered loading, centred on an empty
screen, captured with `adb exec-out screencap`, and measured from the actual
pixels: the fill is the most common colour around the centre, the spinner core
is the pixel within 45 px of the centre with the highest contrast against it.
Evidence: `debug-build/loading-button/` (8 captures plus
`loading-button-centre-crops.png`).

| Theme | Variant | Fill (device) | Spinner core (device) | Contrast | Spinner pixels ≥ 3:1 |
|---|---|---|---|---|---|
| light | primary | (17, 72, 95) | (255, 255, 255) | 9.92:1 | 365 |
| light | secondary | (251, 252, 253) | (17, 72, 95) | 9.66:1 | 437 |
| light | tertiary | (251, 252, 253) | (17, 72, 95) | 9.66:1 | 497 |
| light | destructive | (164, 19, 27) | (255, 255, 255) | 7.81:1 | 435 |
| dark | primary | (142, 204, 232) | (0, 50, 63) | 7.82:1 | 473 |
| dark | secondary | (15, 20, 23) | (142, 204, 232) | 10.55:1 | 560 |
| dark | tertiary | (15, 20, 23) | (142, 204, 232) | 10.55:1 | 582 |
| dark | destructive | (255, 180, 170) | (85, 16, 9) | 8.44:1 | 517 |

Before the fix (device pixels on 17 Sep, and the composited widget test run
against the unfixed code): 2.01–2.11:1 light, 2.31–2.53:1 dark — under the
REQ-A11Y-002 3:1 floor for every variant. After: 7.81–10.55:1.

In this harness the button fills the whole screen. That was the `AppButton`
width defect (see Findings — since fixed); the spinner-vs-fill measurement is
unaffected, because the width fix changed neither the fill, the spinner colour
nor the layer opacity. The composited contrast tests still pass after it.

### Debug build: component gallery, complete — SUPERSEDED

All seven sections were captured on device in light and dark, including the two
missed on 17 Sep. These frames were then **superseded** by the width fix and the
gallery content cleanup: they showed buttons stretched to full width, the old
sample tile ("Right to Equality · Article 14 · Part III"), the old search hint,
and the citation chip "Article 00". They have been replaced by the Session 4
capture; the old contact sheet is kept only as
`debug-build/gallery/superseded/2026-09-25-pre-fix-contact-sheet.png`.

### Capture reliability (25 Sep)

The gallery-only run (`--plain-name "gallery"`) stalled at `loading` again.
The full-file run with `--no-dds` completed, as did the loading-button run.
Every completed run reports the same single tool-side error at load time
(`streamListen ... GoldenFileComparator`), which is not a test case.

### Screen transition to first content (§30.1, ≤ 400 ms) — DEFERRED (ADR 0008)

Articles is the start route, and nothing in a profile or release build
navigates into it. The only navigation is the debug-only gallery push, and
debug timings are not valid for §30.1. No navigation path was created just to
measure it, and the launch-to-first-frame figures above — a different metric —
are not substituted for it.

Formally accepted at the Phase 1 gate review (2026-09-26) as not measurable in
Phase 1. Verification is deferred, not waived, to the first phase gate that
ships a real in-app navigation into a content screen (expected Phase 4 or 5),
which must measure it on a physical device — see
`docs/adr/0008-screen-transition-measurement-deferred.md`.

### Literal TalkBack walkthrough — ACCEPTED LIMITATION (ADR 0009)

> **ACCEPTED LIMITATION — not executable on this device due to MIUI/device
> restrictions.** This is **not a PASS**. No TalkBack result is claimed, and
> none was produced.

adb input injection is refused (`SecurityException: INJECT_EVENTS`), and
TalkBack — which is installed — cannot be enabled from adb (MIUI refuses
`WRITE_SECURE_SETTINGS`). At the gate review on 2026-09-26 the project owner
first took on a manual walkthrough, then decided to skip it for Phase 1 and
record it as an accepted limitation —
`docs/adr/0009-talkback-walkthrough-accepted-limitation.md`.

The accessibility evidence gathered by other means stays valid and is retained:
the semantics trees (`shipped-binary/ui-tree.xml`,
`debug-build/ui-tree-debug.xml` — labels, logical order, "Check again" exposed as
a `Button`), the 48 dp touch targets (115 px at the effective 2.4 px/dp, plus
widget tests), the automated semantics tests, and the text-scaling evidence
(widget tests at 2.0×; ≈ 2.1× measured on device). None of it is TalkBack
evidence.

A literal walkthrough can be performed later on a compatible device, before or
when broader accessibility validation requires it — at the latest for the
§43.1 audit. When it is, record the result here against this checklist:

1. Articles screen (empty state): swipe order is the "Articles" screen title →
   "No Articles yet" → the explanatory line → "Check again"; "No Articles yet"
   is announced as a heading and "Check again" as a button; double-tap on
   "Check again" activates it.
2. Debug build: the app-bar gallery button is announced as "Open component
   gallery, button" and opens the gallery.
3. Gallery: section headings are announced as headings; the loading button is
   announced as "…, loading" and not activatable; the disabled button is
   announced as disabled; badges read as their words; the progress bar reads
   its value.
4. Nothing is announced twice, nothing interactive is skipped, and nothing
   decorative (skeletons, the sheet handle) is announced.

Until then the result stays as recorded above: an accepted limitation, not a
PASS.

## Session 4 — 2026-09-26

### Debug build: component gallery after the width and content fixes

`debug-build/gallery/` — seven frames per theme plus `gallery-contact-sheet.png`,
captured from a debug build of the committed code at `f131786` (no overrides,
no production-code change for this task), opened through the app-bar entry
point with an in-process tap. All seven sections in light and dark; frames 4–7
are identical because the list ends. Every frame differs from the superseded
one it replaces.

What the current gallery shows, and the earlier captures did not:

- Buttons sized to their labels and wrapping, plus an explicit **Full width**
  example; the loading button at full strength; the disabled button dimmed.
- Sample tile "Sample list item · Secondary line · Category"; search hint
  "Try a keyword"; citation chip "Article N · v1.0" — no constitutional content.
- Empty and error actions still full width, as on the Articles screen.
- Overlay trigger buttons sized to their labels.

The run passed all ten on-device test cases; as in every `--no-dds` run it also
reported the single tool-side golden-listener error at load time, which is not a
test case. The capture harness was removed from the repository afterwards.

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

### Non-retryable error state offers no next action — DEFERRED (ADR 0007)

`instrumented-fixture/states/error-nonretryable-light.png`: for a non-retryable
failure (here `authSessionExpired`) the Articles screen shows the message and
**no action at all**, so REQ-UIX-010 and REQ-ERR-003 are unmet for this state.

Deferred to Phase 4 by decision on 2026-09-25 and recorded in
`docs/adr/0007-non-retryable-error-next-action.md`: the right action
("Sign in") needs authentication, and every Phase 1 alternative is dishonest or
dead. Not reachable in the Phase 1 binary. The widget test is renamed to state
the deferral and fails as soon as any action is added; replacing it with an
action-required test is a Phase 4 exit condition.

### Loading button spinner contrast — FIXED

`AppButton` dimmed its whole layer to the disabled opacity while loading, so the
spinner reached only 2.01–2.53:1 against its fill in every variant and **both**
themes (the 17 Sep note said dark was legible; measured, it also failed). Fixed
on 2026-09-25 by dimming only a genuinely disabled button; loading stays
non-interactive and still reports disabled to assistive technology. Composited
contrast tests now cover the rendered component state. Device re-measurement
above: 7.81–10.55:1.

### `AppButton` ignored `isFullWidth` and filled its bounds — FIXED

The button's inner `Container` set `alignment: Alignment.center`, which made it
expand to the maximum bounded constraints it received, so `isFullWidth` had no
effect and under a bounded height the button filled the screen (seen in
`debug-build/loading-button/`).

Fixed on 2026-09-25. Measured by widget test on the 800×600 test surface:

| Case | Before | After |
|---|---|---|
| Default, centred with room to grow | 800 × 600 (the whole surface) | content width × 48 dp |
| `isFullWidth: true` in a 320 px slot | 320 × 600 | 320 × 48 dp |
| Starts loading | size unchanged, but only because it always filled its bounds | size unchanged by design — the label is hidden, not removed, and the spinner slot is always reserved |

`AppEmptyState` and `AppErrorState` relied on the defect for their full-width
action ("Check again", "Try again"). They now set `isFullWidth: true`
explicitly, so the Articles screen looks exactly as captured on device; a test
asserts the action spans the content width (752 px; 138.6 px without the
opt-in). `AppDialog` actions, the section-header action and the gallery's
button row now size to their content, as the default always intended.

### Debug gallery hard-coded constitutional content — FIXED

A scan of every gallery string literal found three items, not one:

| Was | Now |
|---|---|
| List tile "Right to Equality" / "Article 14 · Part III" | "Sample list item" / "Secondary line · Category" |
| Search hint `Try "freedom of speech"` | `Try a keyword` |
| Citation sample `article: '00'`, rendered as "Article 00 · v1.0" — an invented Article number | `article: 'N'`, rendered "Article N · v1.0" — the chip keeps its Article form without a number |

`test/widget/gallery_content_test.dart` now fails on constitutional content in
the gallery, in two layers: a scan of the gallery source, and a scan of every
text the rendered gallery shows (which catches text a component builds, like
the citation chip's "Article <n>"). Run against the old gallery it flagged all
three. The gallery stays debug-only.

Outside the gallery, `lib/` still carries "Article 21" as a format example in
two doc comments (`article_summary.dart`, `articles_screen.dart`). They are
never rendered and make no claim; left unchanged as outside this scope.

### adb input injection is blocked by MIUI

`adb shell input tap|swipe` fails with `SecurityException: ... INJECT_EVENTS`.
Unblocking needs Developer Options → "USB debugging (Security settings)". The
setting had not taken effect on 2026-09-10; on 2026-09-17 and again on
2026-09-25 injection was still refused. Each time it was checked once and not
retried.
Anything that needs adb-driven input could not be done from the workstation.
The work it blocked was covered in-process instead (Loading, Success, Error and
the gallery via `integration_test`), except the literal TalkBack walkthrough,
which is recorded as an accepted limitation (ADR 0009) — not a PASS. The
semantics trees in `shipped-binary/ui-tree.xml` and
`debug-build/ui-tree-debug.xml` remain the screen-reader evidence available.
