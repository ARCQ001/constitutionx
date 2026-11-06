# Local demo runbook (backend-connected)

**Status: PLAN, NOT RUN.** Nothing below has been executed against a database, a device
or a running backend. Each step that writes data needs the owner's scoped authorization
first (see the end). Values of secrets are never written here; only variable names.

This is **local demo connectivity**: the backend runs on the developer PC and one Android
device or emulator reaches it. It is not a hosted deployment, and nothing is exposed to the
internet (no public tunnel).

## 0. Known blocker for a device demo: Android cleartext HTTP

`targetSdk = 36`, and no manifest sets `usesCleartextTraffic` or a
`networkSecurityConfig`. On Android 9+ plain `http://` is therefore refused for **every**
build type, and `dart:io` (used by Dio) honours that policy. The app only allows `http`
when `APP_ENV=development` (REQ-SEC-009); staging and production must be `https`.

Fix (implemented, uncommitted): a **debug/profile-only** network security config
(`android/app/src/{debug,profile}/res/xml/network_security_config.xml`, referenced from the
debug and profile manifests) permits cleartext to `127.0.0.1` and `10.0.2.2` only, with
`includeSubdomains=false` and cleartext denied for everything else. `main` (release) is
untouched: the release APK carries neither the attribute nor the resource. Use a `--profile`
or debug build with `APP_ENV=development`. The alternative is an HTTPS backend with a certificate
the device trusts (a hosted backend, or installing a local CA on the device, which is a
device-settings change).

## 1. Backend (from `backend/`)

Required configuration (names only; values in the git-ignored `backend/.env`, template
`backend/.env.example`): `APP_ENV`, `LOG_LEVEL`, `API_BASE_PATH` (`/api/v1`),
`DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `REDIS_URL`, `JWT_SECRET`,
`JWT_ACCESS_TTL_SECONDS`, `JWT_REFRESH_TTL_SECONDS`, `IDENTIFIER_HASH_SECRET`,
`RATE_LIMIT_ENABLED`, `CORS_ALLOWED_ORIGINS`. Not needed for the current flows: `GEMINI_*`,
`EMBEDDING_*`, `PINECONE_*`, `RETRIEVAL_*`, `RAG_CONTEXT_TOKEN_BUDGET`, `MEDIA_*`.

Services: PostgreSQL 18 (an **isolated demo database**, never the test database
`constitutionx_v3_test`, whose test fixtures downgrade it to base, rebuild it and empty
its tables) and Redis (WSL, ADR 0011 K5;
application logical database 0 — a separate demo database number is safer). The launcher keeps
WSL running for the whole session (a keepalive with no expiry) and starts the Redis service if
it is not active, so no Ubuntu window needs to stay open.

**Do not run `alembic upgrade head` on the demo database.** Migration 0014 was approved by the
owner and applied to the demo by explicit revision on 31 Oct; the demo is at the code's head
(0014). Any future migration needs its own approval, backup and rehearsal. Start everything with
the launcher at the repository root, which never migrates. `backend/.env.demo` also switches on
Role Play written decisions (`ROLE_PLAY_CUSTOM_DECISIONS_ENABLED=true`, 31 Oct), which need
internet for the Gemini free tier:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-demo.ps1
# 1/5 WSL keepalive and the Redis service; 2/5 Chroma on 127.0.0.1:8001; 3/5 the backend on
# 127.0.0.1:8000 with backend/.env.demo (constitutionx_demo, Redis db 1), never migrating;
# 4/5 waits until /api/v1/health/ready reports database, cache and vector store up (on failure
# it prints each dependency's check); 5/5 adb reverse tcp:8000 to the POCO when it is connected
```

Rerunning it is safe: a running keepalive, Chroma or backend is left as it is, and nothing is
reset (data and AI quotas untouched). Close the Chroma and backend windows to stop them.

Bind to `127.0.0.1` only. A physical device reaches it through `adb reverse` (below),
which forwards a port over USB and exposes nothing on the network.

## 2. Content prerequisites (existing tools, in this order)

1. Register the Content Reviewer's app account (`POST /api/v1/auth/register`, or the app's
   Create account screen) on the demo backend: review ledgers name the reviewer by app
   email, and the apply tools require that account to exist.
2. `python -m scripts.load_part_iii --dry-run`, then `python -m scripts.load_part_iii`
   (creates the approved source row; inserts 30 drafts; never verifies).
3. `python -m scripts.apply_part_iii_reviews --check` (no database), `--dry-run`, then apply:
   the 30 committed approvals verify the Articles.
4. `python -m scripts.load_learn_modules --dry-run`, then a write run (8 draft modules + relations).
5. After the owner commits Learn decisions in `data/processed/reviews/learn_modules.jsonl`:
   `python -m scripts.apply_learn_module_reviews --check`, `--dry-run`, then apply.
6. `python scripts/validate_seed.py` (read-only validation).
7. Quiz (tooling in `backend/scripts/quiz/`): `python -m scripts.validate_quiz_candidates`
   (no database), then `python -m scripts.load_quiz_candidates --database-url-env
   DEMO_DATABASE_URL --dry-run`, then a write run adding `--expect-database <demo db>`
   (10 draft questions in 5 draft quizzes; nothing verified or published). After the owner
   writes `data/processed/reviews/quiz_questions.jsonl`: `python -m scripts.apply_quiz_reviews
   --check`, `--database-url-env DEMO_DATABASE_URL --dry-run`, then the write run. Until a
   quiz is approved and published that way, the Quizzes tab correctly shows "No quizzes yet".

8. Amendment Acts (migration 0014; nothing is served until the owner decides). The owner's
   decisions are recorded with `python scripts/record_owner_decision.py amendment_act
   <act numbers> approved|rejected …`, each bound to the Act's decision fingerprint in the
   current batch (`docs/content-review/amendment-acts-batch-*.md`). Then load the Acts as drafts
   with `python -m scripts.amendments.load --database-url <demo url> --extraction
   data/processed/amendment_acts.jsonl`, and apply the decisions with `python -m
   scripts.amendments.review check` (no database), `apply --database-url-env DEMO_DATABASE_URL
   --dry-run`, then `apply --database-url-env DEMO_DATABASE_URL --expect-database
   constitutionx_demo`. A second apply changes nothing.

Steps 2–6 read `DATABASE_URL`; point it at the demo database only. The quiz commands never
fall back to it: they read the variable named by `--database-url-env`, and a write run must
name the expected database and refuses `constitutionx_v3_test`.

## 3. Mobile build (from `mobile/`)

```powershell
flutter pub get
dart run build_runner build
# emulator:          API base http://10.0.2.2:8000
# USB device:        adb reverse tcp:8000 tcp:8000   then API base http://127.0.0.1:8000
flutter build apk --profile --dart-define=API_BASE_URL=http://127.0.0.1:8000 --dart-define=APP_ENV=development
adb install -r build\app\outputs\flutter-apk\app-profile.apk
```

`API_BASE_URL` is the origin only; the app appends `/api/v1`. Plain HTTP works only in the
debug/profile builds (§0) and only with `APP_ENV=development`. Release builds are still debug-signed (production
signing is pending).

## 4. Walkthrough (expected result → evidence to capture)

| Step | Expected | Capture |
|---|---|---|
| Sign in with a demo account | Lands on Articles; Home tab available | screen recording |
| Home | Server XP and streak tiles (0 for a new account); Explore links | screenshot |
| Articles → Article 21 | Official text with provenance; "Your progress" panel | screenshot |
| (opening) | One `started` event sent; no completion inferred | backend access log line `POST /api/v1/progress/events` 200 |
| Learn → "Right to Freedom" (only if approved and loaded) | Module with its linked Articles in order | screenshot |
| Mark as complete | "Completed" badge; snackbar "Saved. You earned N XP." (Article 5, module 20) | screenshot |
| Home again | XP total re-read from the server | screenshot |
| Quizzes | Approved quiz list, or "No quizzes yet" while none is loaded | screenshot |
| Quiz → answer → Submit | Score, per-question feedback, XP | screenshot |

## 5. Disconnection, restart and retry check (local progress queue)

Aeroplane mode does **not** reliably cut the app off here: over USB, `adb reverse` carries the
traffic through the cable, and an emulator reaches `10.0.2.2` through the host. Break the
transport itself instead:

- USB device: `adb reverse --remove tcp:8000` to disconnect; `adb reverse tcp:8000 tcp:8000`
  to restore. (Stopping uvicorn also works; it exercises the same retry path.)
- Emulator: stop uvicorn (Ctrl+C) to disconnect; start it again to restore. Do not change
  the emulator's or device's network settings.

Steps:

1. While connected, open an Article not yet completed and leave it on screen (its text is
   already loaded in memory).
2. Disconnect as above, then tap **Mark as complete** → "Marked complete. Saved on this
   device — waiting to sync."; Home shows "1 update saved on this device, waiting to sync."
3. Force-stop the app (`adb shell am force-stop com.constitutionx.app`) and reopen it, still
   disconnected → the waiting update is still counted on Home. Article and Learn screens
   now show the offline error: **there is no offline content cache** (REQ-CACHE-002–005 not
   built). Only the progress queue is persisted; that is what this check shows.
4. Restore the transport and bring the app to the foreground (or tap **Sync now** once the
   retry wait has passed) → the update disappears, the Article shows **Completed**, and XP
   rises once.
5. Evidence: screenshots of each state, and backend access-log lines for
   `POST /api/v1/progress/events`. A resend after a lost answer carries the same
   `Idempotency-Key` and is answered `meta.replayed: true`, awarding no XP twice.

Sending happens only while the app is open: there is no background sync and no
connectivity listener.

## 6. Not in this runbook

Hosted backend, HTTPS certificates, production signing, Play distribution, AI Teacher,
Visual Learning, Video, Scenario, Role Play: none exists or is configured yet.
