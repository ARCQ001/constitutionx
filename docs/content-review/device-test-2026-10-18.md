# Physical-device test — 18 October 2026

Phone: model 2201117PI (HyperOS V816), USB, `adb reverse tcp:8000`. Backend: local demo
(`constitutionx_demo` at revision 0009, Redis db 1), AI switched off (no keys; migration 0010 not
applied). App: profile build, debug-signed (same certificate as the installed app, `e73d5afe…`),
updated in place; first-install time unchanged (data preserved). Account: the designated synthetic
account, already signed in on the phone (no credentials typed).

How the UI was operated: HyperOS blocks `adb shell input` (INJECT_EVENTS), so flows were run by an
integration test built into a profile APK (`integration_test/device_flows_test.dart`), installed
with `adb install -r` and launched with `am start` — the real app entry point, real network, real
backend. Screens were read with `uiautomator dump`. `flutter drive` is not used: at the end of a
run it tries to uninstall the app (observed once; it failed only because the phone had
disconnected — no data was lost).

## Results (observed)

| Module | Device result | Backend evidence | Remaining blocker |
|---|---|---|---|
| Auth / session | **Passed**: signed in after update and after 3 forced restarts; expired access token refreshed automatically | `POST /auth/refresh 200` | — |
| Articles | **Passed**: list, detail (Article 22, 25) from the API | `GET /articles 200`, detail `200` | — |
| Progress / XP | **Passed**: Article 22 completed via the UI → XP 10→15, completed 2→3, streak 1→2 | `user_progress (15, 2)`; +1 `article_explored` | — |
| Duplicate submission | **Passed**: double tap on "Mark as complete" (Article 25) → XP 15→20 once | completed 3→4, one new XP event | — |
| Offline | **Passed**: no backend reachable → "You're offline. Connect to the internet and try again." + Try again, still signed in; relaunch after reconnect loads | — | Tapping "Try again" not possible (input blocked) |
| Learn | **Passed (empty state)**: "No modules yet" | `GET /learn/modules 200`, 0 verified | Owner source review |
| Quiz | **Passed (empty state)**: "No quizzes yet" | `GET /quizzes 200`, 0 published | Owner decisions |
| Role Play | **Passed (empty state)**: "No scenarios yet" | `GET /role-play/scenarios 200`, 0 verified (2 drafts unserved) | Owner review of drafts |
| AI Teacher | **Passed (honest unavailable)**: question → "temporarily unavailable"; documents → same | `POST /ai-teacher/messages 503`, `GET /ai-teacher/documents 503` | Free keys; C1–C13; migration 0010 |
| Scenario Engine | Not implemented in the app (graph + Rule Engine only, automated tests) | — | D7, API, screens |
| Video | Not implemented end to end (transcode + signing verified on the laptop) | — | Video, captions, storage |

## Measurements (profile build, USB, local backend)

| Metric | Value |
|---|---|
| Cold start to first frame (`am start -W`, 3 runs) | 1,445 / 1,232 / 1,255 ms (first run after install 2,811 ms) |
| Launch to Articles list visible (incl. API) | 2.6–3.2 s (uiautomator polling, 0.5 s granularity) |
| Articles list first paint after app start (in-app) | 513–555 ms |
| Article detail open (tap → text visible) | 177–178 ms |
| AI Teacher request → unavailable message | 128–130 ms |
| Articles scroll (4 flings down + 4 up), frame build | avg 0.64 ms, p90 1.51, p99 3.85, worst 5.51; 0 missed build budgets |
| Articles scroll, frame raster | avg 7.72 ms, p90 15.44, p99 20.97, worst 22.89 |

Display modes 60 Hz and 90 Hz; the active rate during the scroll was not recorded. At 90 Hz
(11.1 ms budget) raster p90 exceeds the budget; at 60 Hz (16.7 ms) it is within it. Warm start
was not measured (the Home key is also blocked input).

## Defects found and fixed during this run
- AI Teacher endpoints touched their tables while AI was switched off (a 500 where 0010 is not
  applied); now every endpoint answers an honest 503 first (test added).
- Device-test harness: binding initialisation order (HTTP was stubbed), keyboard text entry,
  merged accessibility labels, Articles tab scroll memory.
