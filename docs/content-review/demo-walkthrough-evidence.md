# Local demo walkthrough — evidence (2026-10-17)

Real backend (uvicorn on `127.0.0.1:8000`), isolated database `constitutionx_demo`
(local PostgreSQL, port 1986, migration `0008`), WSL Redis logical database 1, reached
from an Android phone over USB with `adb reverse tcp:8000 tcp:8000`. No credentials,
tokens or connection strings are recorded here.

## Environment

| Item | Value |
|---|---|
| Repository | `feature/p06-learn` at `e421e8f6c276e74bc88746deea37021fb6e4da65` (CI run 38930538336 green) |
| Phone | Xiaomi `2201117PI`, Android 13 (SDK 33), arm64-v8a, MIUI |
| App | `app-profile.apk` (profile build, `APP_ENV=development`, `API_BASE_URL=http://127.0.0.1:8000`), SHA-256 `db84e55dcb89d9e4555364e4c23093edf1b2b229cb34b49ba8543be8f22db4ea`; fresh install, no data cleared |
| Content | 30 Part III Articles verified by the Content Reviewer's 30 committed approvals; 8 Learn modules, 5 quizzes, 10 questions loaded as drafts (not served) |
| Account used | a synthetic `*@example.test` account; the Content Reviewer's account was not used |

## Manual observations (reported by the owner, on the phone)

1. Signed in successfully with the synthetic account.
2. Article 14 displayed and was marked complete.
3. Home showed 10 XP and a 1-day streak.
4. After closing and reopening the app, the session remained active, Article 14 remained
   completed and XP stayed 10.

## Server-side checks (read-only, on `constitutionx_demo`)

| Check | Result |
|---|---|
| Baseline before the phone session (API) | 5 XP, streak 1, only Article 21A completed |
| `progress_item` for the account | Article 14 `completed` (completed_at set); Article 21A `completed` (completed_at set) |
| `user_progress` | `xp_total` 10, `streak_days` 1, `last_activity_date` 2026-10-17 |
| `xp_event` ledger | two rows, both `article_explored`, 5 XP each: Article 21A at 04:37:36 UTC, Article 14 at 04:57:41 UTC — exactly one first-completion award per Article |
| Sum of `xp_event` | 10 (matches `xp_total`) |
| App startup on the phone | started to the Sign in screen; no crash, SQLite, network or cleartext errors in the app's own log lines |

Earlier the same day, against the same backend (scripted, synthetic account): Article list
paginated 12 + 12 + 6 = 30 unique; a same-key replay of a completion returned
`meta.replayed: true` with no extra XP; the same key with another body was refused
`409 CONFLICT_IDEMPOTENCY_KEY_REUSED`; progress and XP were unchanged after a backend
restart.

## Observed limitation

Registration is limited to 3 per hour per client IP. Through `adb reverse` every client
(phone, browser, scripts) appears as `127.0.0.1`, so the hour's quota was used by earlier
registrations and the phone's sign-up attempts were refused with `429 RATE_LIMITED`
(refused attempts are not counted and created no account). Plan demo accounts in advance.

## Not shown in this walkthrough

Learn modules and quizzes (drafts awaiting the Content Reviewer), offline content caching
(not built), and every module not yet implemented.
