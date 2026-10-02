# Phase 4 — authentication and security: evidence

Recorded on 2026-10-02 against `b07b7c5` (branch `feature/p04-auth-security`; the
backend is unchanged since `c9e2361`). Stage 11 decisions S11-D1 to S11-D13 govern
how it was gathered. Every figure below is as measured; nothing was tuned, and no
measurement was repeated to obtain a better number.

## Summary

| Gate | Budget | Result |
|---|---|---|
| §42: §32 auth tests pass, including refresh-reuse detection and revocation | all pass | **Met.** CI run `36914630357` on `b07b7c5`: 1,884 backend tests passed, 0 skipped |
| Auth endpoints, p95 at 8 concurrent (§30.1, S5-D13) | ≤ 300 ms | **Met** for all seven (worst: login, unknown email, 185.7 ms) |
| `/health/ready` before and after Phase 4 (REQ-PERF-005) | ≤ 300 ms | **Met** (every p95 under 5 ms) |
| Cold start to first meaningful screen | ≤ 3 s | **Met.** Signed out (release) worst 994 ms; signed in (profile) worst 2,032 ms |
| Sign-in → Articles, route push to first content (ADR 0008 step 1) | ≤ 400 ms | **Met.** Worst 78.1 ms over six runs |
| ADR 0008 step 2: a skeleton in the first frame after the transition | skeleton | **Not met.** No skeleton is ever painted; the first visible frame already shows the empty state |
| Sign-in screen frames (§30.1) | < 1% janky | **Not met.** 6 of 275 frames over the build budget (**2.18%**) |
| `flutter_secure_storage 11.2.0` on device (F2, S9-D7) | works | **Met.** The session survives cold starts; sign-out clears it |

**The Phase 4 performance gate is blocked** (§30.5: "A budget breach blocks the
gate") by the sign-in screen's frame timings. ADR 0008 cannot be superseded, because
its step 2 is not met.

The §42 auth tests include `tests/auth/test_refresh_reuse.py` (reusing a rotated
token revokes the family forward; one token raced rotates once, then counts as
reuse), `tests/auth/test_refresh.py` (absolute family expiry) and
`tests/auth/test_logout.py` and `test_logout_failures.py` (the presented token and
every successor revoked, the access token denylisted, a refresh after logout
refused).

## Environment

| | Backend | Device |
|---|---|---|
| Hardware | Intel Core i5-1145G7, 8 logical CPUs, Windows 11, on mains power | Xiaomi POCO M4 Pro (`2201117PI`) — the Phase 1 device |
| Software | Python 3.12.6; PostgreSQL 18.6 (local, port 1986); Redis 8.10.2 (WSL2) | Android 13 (API 33), MIUI V816, 1080×2400 at density 384 (2.4 px per dp) |
| State | CPU probe (one Argon2id hash, shipped profile): median 26.0 ms before the runs, 27.4 ms after — unthrottled | Charging on AC; load average 15–20 throughout; battery 73% at the first runs, 30–34% later (it drained while charging) |

## Backend performance

**Method.** The harness is kept outside the repository, as in Phases 2 and 3.
Endpoints run in-process through the full middleware stack (httpx `ASGITransport`),
with rate limiting on, against the test database `constitutionx_v3_test` and Redis
database 15, both emptied before and after. Each request comes from its own peer
address, so every limit runs but none refuses (S11-D7). 30 warm-up requests, then
300 timed samples per workload. Figures are client-observed, an upper bound on
server time. Gate: p95 at 8 concurrent ≤ 300 ms; 1 and 16 concurrent are reported,
not gated. Run 2026-10-02 01:07–01:15 UTC, one Redis process throughout.

| Endpoint | Workload | c1 p95 | c8 p50 / p95 / p99 | c16 p95 |
|---|---|---:|---:|---:|
| `POST /auth/register` | duplicate (no Argon2) | 6.17 | — | — |
| `POST /auth/register` | new account | 49.44 | 148.98 / **168.30** / 197.15 | — |
| `POST /auth/login` | success | 44.5 | 142.3 / **158.7** / 170.6 | 342.0 |
| `POST /auth/login` | wrong password | 33.7 | 132.1 / **147.3** / 184.8 | 348.4 |
| `POST /auth/login` | unknown email | 35.2 | 141.4 / **185.7** / 214.9 | 298.5 |
| `POST /auth/refresh` | valid | 8.6 | 46.6 / **58.6** / 75.5 | 158.0 |
| `POST /auth/refresh` | reuse detected (401, family revoked) | 11.8 | — | — |
| `POST /auth/logout` | 204 | 13.7 | 60.2 / **114.7** / 131.1 | 211.5 |
| `GET /auth/me` | 200 | 5.5 | 32.1 / **39.3** / 77.2 | 68.8 |
| `PATCH /auth/me` | 200 | 7.0 | 37.0 / **44.0** / 48.8 | 107.0 |
| `DELETE /auth/me` | 202 | 48.7 | 153.9 / **190.0** / 203.8 | 383.1 |

All times in ms. Integrity checks held: logout and deletion left no refresh token
live, and every denylist key count was exact. Successful and wrong-password login,
and deletion, exceed 300 ms at 16 concurrent; they are not gated (an Argon2-bound observation, re-measured on
production hardware in Phase 23).

**Argon2id profiles (D10, S3-D2).** One verification, end to end including the
semaphore wait:

| Profile | c1 p95 | c8 p95 (best semaphore) | c16 p95 (shipped semaphore 4) |
|---|---:|---:|---:|
| RFC 9106 low-memory (t=3, 64 MiB, p=4) | 86.7 | 592.0 (semaphore 2) — fails the budget | 1,248.1 |
| OWASP minimum (t=2, 19 MiB, p=1) — **shipped** | 35.6 | 144.9 (semaphore 4) | 250.6 |

**`/health` before and after Phase 4 (REQ-PERF-005).** Real uvicorn, 300 warm-up then
3,000 sequential keep-alive requests, two interleaved rounds; "before" is `develop`
(`1468365`, no Redis check) run from a temporary `git worktree`, since removed.

| Build | `/health/live` p95 (r1 / r2) | `/health/ready` p50 / p95 (r1) | `/health/ready` p50 / p95 (r2) |
|---|---:|---:|---:|
| Before (`1468365`) | 1.15 / 1.14 | 2.37 / 4.67 | 1.98 / 2.90 |
| After (`b07b7c5`) | 1.27 / 1.35 | 2.35 / 3.32 | 2.48 / 4.09 |

The Redis check added in Phase 4 is lost in round-to-round noise.

## Device measurements

**Evidence classes — never mixed** (as in Phase 1):

| Folder | Build | What it shows |
|---|---|---|
| `shipped-binary/` | Release, the CI stage 13 command (`API_BASE_URL=https://api.constitutionx.invalid`, `APP_ENV=staging`) | What a user installs; it cannot sign in, by design |
| `development-profile/` | Profile, `APP_ENV=development`, `API_BASE_URL=http://10.105.114.110:8000` (the development backend on the LAN) | Signed-in start, the restored session, sign-out |
| `instrumented/` | Profile, driven by a NOT-FOR-MERGE `integration_test` (never committed) with vsync-paced frames | Frame timings, the transition, and states that need input |

MIUI blocks adb input injection (as in Phase 1), so every interaction was driven
in-process by that harness, and captures were taken with `adb exec-out screencap`.

### Cold start (`am start -W` TotalTime, force-stop between runs)

| Path | Build | Excluded first launch | Runs (ms) | Mean / median / worst |
|---|---|---:|---|---|
| Signed out → sign-in | Release | 6,364 (first after install) | 907 · 991 · 957 · 972 · 994 · 979 | 966.7 / 975.5 / 994 |
| Signed in → Articles (session restored) | Profile | 2,146 | 2,032 · 1,533 · 1,248 · 1,072 · 1,517 · 1,539 | 1,490.2 / 1,525 / 2,032 |
| After sign-out → sign-in (F2) | Profile | 1,796 | 1,945 · 1,554 · 1,735 | 1,744.7 / 1,735 / 1,945 |

Against Phase 1 (REQ-OBS-013): Phase 1's release cold start was a 398 ms mean
(10 Sep, idle device, opening straight to Articles). Phase 4's signed-out release
start is about 570 ms slower. The stored session is now read from secure storage
before the first frame (no splash route, ADR 0011), and the device load average was
about 17–20. The difference is recorded as observed; its causes are not separated.

`--trace-startup` (profile, `development-profile/start_up_info.*.json`):

| Start | Framework initialised | Framework init → first frame | First frame rasterised |
|---|---:|---:|---:|
| Signed in | 526.3 ms | 396.2 ms | 1,644.6 ms |
| Signed out | 1,022.7 ms | 287.3 ms | 1,907.7 ms |
| Phase 1 (for comparison) | — | 10.1 ms | 1,209.1 ms |

### Sign-in screen frame timings — budget breached

`instrumented/sign_in.timeline_summary.json`. A traced sequence on the sign-in
screen: focus the email field, set the text, focus the password field, set the text,
show and hide the password, submit a wrong password, and wait for its error.

| | Frames | Average | p90 | p99 | Worst | Over 16.67 ms |
|---|---:|---:|---:|---:|---:|---:|
| Build | 275 | 2.53 ms | 3.71 ms | 25.49 ms | 45.10 ms | **6 (2.18%)** |
| Raster | 274 | 4.00 ms | 6.70 ms | 13.61 ms | 110.91 ms | 2 (0.73%) |

Budget: < 1% janky frames (§30.1). **Breached.** Five of the slow build frames
(18.4–34.5 ms) and one raster frame (18.9 ms) fall 0.26–0.57 s into the trace, just
after the first field receives focus and the device keyboard opens; the 45.1 ms
build frame and the 110.9 ms raster frame fall together about 2.0 s in, around the
next focus change. This is one run, on a freshly installed profile build, with the
device's own keyboard and a load average near 20. Those are conditions, not a
diagnosis; no cause is claimed and nothing was changed.

### Sign-in → Articles (ADR 0008)

`instrumented/transition_runs.json`. Six sign-ins, each with the development backend
answering; for every frame the harness recorded whether the Articles route existed
(offstage included), whether it was visible, and what it showed. Time runs from the
vsync start of the frame in which the route is first built to the raster finish of
the first frame showing its content, so the network round trip is excluded.

| Run | Push frame | First visible frame | First content | Skeleton seen | Push → content |
|---|---|---|---|---|---:|
| 1 | 1332 (offstage) | 1333 | empty state | no | 78.1 ms |
| 2 | 2870 | 2871 | empty state | no | 41.0 ms |
| 3 | 4385 | 4386 | empty state | no | 38.6 ms |
| 4 | 5919 | 5920 | empty state | no | 43.5 ms |
| 5 | 7466 | 7467 | empty state | no | 48.9 ms |
| 6 | 8982 | 8983 | empty state | no | 49.2 ms |

Median 46.2 ms, mean 49.9 ms, worst 78.1 ms against ≤ 400 ms. The route is built
offstage for one frame, and its first visible frame already shows the empty state:
the temporary repository (ADR 0006) answers before the next frame, so a skeleton is
never painted.

ADR 0008's steps: (1) measured on a physical mid-range device in a profile build,
several runs — done; (2) a skeleton in the first frame after the transition —
**not met**; (3) numbers recorded against ≤ 400 ms — done, within budget; (4)
superseded — **not done**, because step 2 is not met.

### Secure storage on the device (F2, S9-D7)

- Signed in through the app, then cold-started seven times: every start restored the
  session and opened Articles (`development-profile/ui-tree-articles.xml`).
- Signed out through the app's own Sign out action, then cold-started four times
  (one excluded first launch and three measured): every start opened sign-in (`development-profile/ui-tree-after-sign-out.xml`). The
  app's data was never wiped in between — its first-install time stayed fixed — so
  the session was cleared by sign-out, not by a reinstall.

## Accessibility

**Verified on the device** (semantics dumps, light theme release and dark profile):

- Sign-in: title "Sign in", the "Email" and "Password" labels, both fields, the
  "Show password" button (115×116 px ≈ 48×48 dp) and "Sign in" (964×115 px, 48 dp
  tall), in reading order. The password field is reported as a password field, and
  the capture with a password in it shows it masked.
- Articles: title, "Sign out" (115×134 px ≈ 48×56 dp), the empty state's heading and
  message, and "Check again" (48 dp tall), in a logical order. Only the app's own
  nodes are in either dump.
- **Finding — not fixed:** the email and password fields have **no accessible name
  of their own**: `AppTextField` draws its label as a separate text node above the
  field, so a screen reader reaches an unnamed edit box. Recorded only; `AppTextField`
  is unchanged.

**Verified by widget tests in `b07b7c5`:** 48 dp targets (the password toggle exactly
48×48), the "Show password" / "Hide password" labels, the live-region failure
message, focus order email → password → toggle → Sign in, 200% text in both themes,
autofill hints, and no autocorrect or suggestions on the credential fields.

**200% text on the device: not verified.** MIUI refuses shell writes to system
settings (`WRITE_SETTINGS`), and the font size was not set by hand, so 200% is
covered by widget tests only. A capture attempted at that point showed 100% text and
was discarded.

**Contrast:** the existing token tests cover the design system's pairs. The sign-in
failure text (error on background) is not covered by any test; calculated from the
tokens it is 7.61:1 in light and 10.91:1 in dark, against the 4.5:1 required.

**Not claimed: any TalkBack result.** No TalkBack walkthrough was performed (ADR
0009). Under S11-D8 that limitation is extended to Phase 4's new UI by the owner's
decision, recorded in ADR 0011's results; ADR 0009 stays Accepted.

## Captures

| File | Build | Shows |
|---|---|---|
| `shipped-binary/sign-in-light.png` | Release | Sign-in, light theme |
| `shipped-binary/sign-in-dark.png` | Release | Sign-in, dark theme |
| `development-profile/articles-signed-in-dark.png` | Profile | Articles after a signed-in cold start, with Sign out |
| `instrumented/sign-out-confirmation.png` | Instrumented | The Sign out confirmation |
| `instrumented/sign-in-refused-deletion-pending.png` | Instrumented | A refused sign-in that retrying cannot fix: the message and "Use a different account" |

Plus the semantics dumps (`ui-tree-*.xml`) and timing files listed above.

## Privacy and security

- The fixture accounts `phase4.evidence@example.test` and `phase4.pending@example.test`
  exist only in the development database (S11-D11); their throwaway passwords were
  generated for this run and are recorded nowhere in the repository. The only
  personal-looking data in any capture is the fixture address.
- Every capture was reviewed by eye: status bars show system icons only. Every dump
  and timing file was scanned for the fixture emails and passwords, token-shaped
  strings and authorisation headers: none found.
- Benchmark outputs, application logs and device-test logs were secret-scanned
  (none found) and are not committed. The device-test harness was never committed.
- Running `develop` (`1468365`) for the "before" figures without its two pool
  settings produced a validation error that echoed a truncated settings dictionary
  (the development database's port and name, no password): that build predates
  Phase 4's `hide_input_in_errors`. The log was deleted.

## Deviations from the Stage 11 contract

- **200% text on the device** was not obtainable (above).
- **Five captures, not about six:** the 200% capture is the missing one.
- **The LAN changed during the session.** The phone and laptop first shared
  192.169.96.x, then 10.105.114.x; the phone also switched between saved networks
  for a while. Every device step ran only after the phone reached the backend from
  the laptop's current address; the development build targets `10.105.114.110`.
- **A first signed-in cold start was invalid and is not used:** the test runner had
  uninstalled the app, wiping the stored session, so those six starts (profile,
  2,382 · 2,066 · 1,160 · 2,393 · 1,069 · 1,184 ms) opened sign-in. The runner was
  then invoked with `--keep-app-running`, and the signed-in figures above come from a
  verified restored session.
- **A first transition run was invalid and is not used:** the harness missed the
  route's offstage first frame, so its figures (11.6–48.6 ms) covered only the first
  visible frame. The corrected harness produced the table above. The frame-timing
  trace was not repeated.
- **The harness's first attempt sent no sign-in:** the device keyboard ignored the
  test's text entry, so the harness set the fields through their controllers
  instead. That changed only the uncommitted harness.
- **`pm clear` is refused by MIUI;** a clean state was made by uninstalling and
  reinstalling instead.
- **Stay awake** read as off (`stay_on_while_plugged_in=0`) throughout; the device
  stayed awake and unlocked, which was checked before every step.

The device's settings were left as found: dark mode on, font scale 1.0, animation
scales 1.0, screen-off after 10 minutes.
