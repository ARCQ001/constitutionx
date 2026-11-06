# Gates and device checks, 1 Nov 2026

Branch `feature/p06-learn`. Emulator only (Pixel_4 AVD, a separate installation), demo backend, the designated synthetic account; not phone evidence. Harnesses in `mobile/integration_test/` built as profile APKs, installed with `adb install -r` (data kept), launched with `am start`, never `flutter drive`. Inputs are synthetic; AI calls used the configured Gemini free tier. Builds and gates were never run alongside an emulator run.

## Learn (`device_learn_test.dart`, `emulator/learn_*`)

First run **32/32 flows passed**, restart run **7/7**, no Flutter errors. Every text the reader showed was hashed on the laptop: **25/25 identical to the approved extraction** (`emulator/learn_texts_verified.txt`), including texts read offline from the device copy before and after the restart.

- Outline (624 served, 506 Article entries); the Preamble, Part I and its contents, Articles 1, 2, 2A (omitted notice), 3, 4 with previous/next, and the Part V Articles 52, 53, 74–78, each with its approved explanation version; all 11 layouts as structured blocks; search by number; bookmark added and removed (the existing bookmark untouched); timed search typing and scrolling.
- Save for offline reading: 506 Articles stored; success shown only after the copy was stored (checked in the store at that moment). A save tried while offline kept the existing copy and offered a retry.
- Offline reading with the backend unreachable: the Preamble, Part I, Article 2A, Article 4, Article 21 (opened by route), Articles 60 and 74, the Eighth Schedule, with explanations, from the device copy.
- After the app was stopped and relaunched: session kept, saved copy kept, Article 4, Article 21 and the Eighth Schedule read offline with their explanations, bookmark kept, "Continue reading" opened the last place.

The 31 Oct failures (26/31, 4/6) were in the harness: the save button and Article 4's text were below the fold or behind a restored scroll position, the Part I contents were scrolled the wrong way, and "timed scrolling" expected Articles where Part III lists headings. The one app defect found while diagnosing them (a stale keep-alive connection treated as "offline") is fixed in `4f15d99`.

## Scenario Engine and Role Play (`device_engines_test.dart`, `emulator/engines_*`)

Built after the network fix. First run **10/10 flows passed**, restart run **2/2**, no Flutter errors.

- Scenario list (both situations). The Article 22 situation was analysed in 6.4 s. A second tap while busy was ignored. The citation "Article 22 · v2026-05-01" opened the reader on Article 22 with its text loaded.
- The Prime Minister situation: options marked "Not decided yet: more information needed", with the missing facts asked for (4.5 s).
- Backend unreachable: "You're offline. Connect to the internet and try again."; the retry analysed the situation.
- Role Play list (three scenarios); the Prime Minister profile. A predefined decision was recorded, and its citation opened the reader on Article 22 with its text loaded. A written decision was assessed in 6.9 s ("Cannot determine from available facts or verified coverage"). The Prime Minister scenario was played to its summary.
- Restart: the arrest session resumed where the first run left it and was completed.
- **XP once per scenario** (`emulator/xp_after_runs.txt`, read-only database query): 10 completed sessions for the synthetic account, exactly one 15 XP event per scenario (both from 31 Oct); none added by the 1 Nov runs.

The citation steps were strengthened today. Before, they waited only for a reader screen; an earlier run of the same flows (10/10, 2/2) showed the reader opening but did not prove which Article loaded. They now assert, from the reader's controller, that the cited Article loaded.

## Served on the demo (`served_counts.txt`, read-only API as the synthetic account)

Learn: 624 entries (506 Articles, 118 other units), 498 explanations, 11 structured layouts, offline pack 2.91 MB. Scenario Engine: 2 situations. Role Play: 3 scenarios, 3 roles. Amendment Acts: 0 (none decided). Retrieval: 40 chunks (Part III and Part V Articles 52, 53, 74–78).

## Launcher

`start-demo.ps1` rerun against the running demo: it found the WSL keepalive, Redis active, Chroma and the backend already listening, confirmed readiness (database, cache and vector store) in 9.4 s, and changed nothing. It reported the POCO as not connected.

## Gates

One complete run of each on the final candidate, commit `3442e93`, with no uncommitted code (`git status` empty for `backend/` and `mobile/`). Nothing else was running: the emulator had been shut down.

- **Backend** (`backend_gate.log`, `backend_junit.xml`, 08:46–09:07): `ruff format --check` clean (506 files); `ruff check` clean; `mypy` clean (501 source files); pytest **3,580 passed, 0 failed, 0 errors** (23 warnings) in 20 min 35 s. 31 Oct: 3,566 passed.
- **Flutter** (`flutter_gate.log`, 09:07–09:11): `dart format --set-exit-if-changed lib test integration_test` clean (288 files); `flutter analyze` no issues; `flutter test` **889 passed, 0 failed**. 31 Oct: 882 passed.

## Normal APK (built from `d040d17`; app code has not changed since)

`ConstitutionX-normal-2026-11-01-ab72d236.apk` in Downloads. Profile build (`--profile`, `API_BASE_URL=http://127.0.0.1:8000`, `APP_ENV=development`), not a release build.

- SHA-256 `ab72d236ab05fb6853181e50f002e493bac5d7abbd3078b1717dff187252edf8`.
- `com.constitutionx.app`, version 1.0.0 (1).
- Signed with the Android debug key, certificate SHA-256 `e73d5afe73824795693d4e4391d75eb926c9e73ddae504850231cfe73f516faf`: the same key as the app installed on the phone, so `adb install -r` keeps its data.
- No harness code in it.
- It contains the keep-alive fix, which the 31 Oct APK (`a0289f0a…`) does not.
- `mobile/lib`, `pubspec` and `android/` are identical between `d040d17` and `3442e93`.
- Not installed on any phone yet.
