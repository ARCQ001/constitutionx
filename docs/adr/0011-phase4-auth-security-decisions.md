# ADR 0011 — Phase 4 authentication and security decisions

- **Status:** Accepted
- **Date:** 2026-09-27
- **Phase:** 4 (Auth + security)
- **Decision owner:** project owner, through the Phase 4 decision memo and the final
  implementation plan (B1–B16, K1–K6, D1–D18)
- **Requirements:** REQ-PHZ-001 (Phase 4 gate), REQ-SEC-002–008, REQ-SEC-011–017,
  REQ-API-002/004/010/011, REQ-OBS-002/003/005, REQ-FE-003–010, REQ-CACHE-010,
  REQ-ERR-003, REQ-ENV-001/004, REQ-DOC-005, REQ-TECH-001; deferred in part:
  REQ-ACC-002–008, REQ-NTF-003
- **Amends:** `docs/purpose.md` v3.1 → v3.2 (K4), in the commit that follows this one

## Context

Phase 4 ends at the section 42 gate: "§32 auth tests pass incl. refresh-reuse
detection and revocation". Section 32 fixes the token lifetimes, the claims, rotation,
reuse detection, the Redis denylist and Argon2id; section 9.6 fixes the auth rate
limits; section 26 fixes the Flutter token rules. The specification is silent on the
request and response shapes, on most auth error codes, on how the login limit's
"IP + account" key is formed, on proxy trust, on how identifiers are hashed, on
whether a refresh session slides, and on how deletion revokes other devices.

Section 0.3 forbids silent interpretation. This record fixes every such decision
before any Phase 4 code is written. Measurements and evidence are appended to it at
the Phase 4 gate, when ADR 0007 and ADR 0008 are superseded.

## Scope

**In:** `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`;
`GET` / `PATCH` / `DELETE /auth/me` (the deletion request only); Argon2id; HS256 JWTs;
refresh rotation with reuse detection; the Redis denylist and auth rate limits;
ownership authorization; keyed identifier hashing; a Redis readiness check; Phase 2
findings #1 and #2; and on mobile the minimum ADR 0007 needs (below).

**Out:** purge and the purge worker, export, the grace period and cancellation,
device endpoints and FCM, a registration UI, Profile and account-management UI,
password reset, email verification, email or password change, admin and reviewer
roles, metrics, TLS deployment, content APIs and the Articles repository swap
(ADR 0006), and every AI, video, quiz, role-play and scenario feature. No schema
migration.

## Scope decisions (B1–B16)

| # | Decision |
|---|---|
| B1 | Minimum mobile auth: sign-in, secure token storage, Dio, single-flight refresh, the redirect guard, auth state, the ADR 0007 "Sign in" action. No registration UI |
| B2 | Deletion *request* only: `DELETE /auth/me` marks the account and revokes every session. No purge, worker or export |
| B3 | C1 (ADR 0010) is not resolved; reviewer foreign keys and `content_review` are untouched. C1 blocks purge, not Phase 4 |
| B4, B5 | Contracts and error catalog proposed before implementation; approved as K1 and K2 |
| B6 | Backend: Argon2id, JWT and async Redis libraries. Mobile: Dio, flutter_secure_storage, json_serializable. Pinned in K6 |
| B7 | Local Redis without Docker; CI may use a service container (K5) |
| B8 | Token families follow the existing `replaced_by` chain; no `family_id` column |
| B9 | Passwords 12–128 characters, no composition rules, Argon2id |
| B10 | Device endpoints deferred; `device_token` untouched |
| B11 | `user_id_hash` and `user_agent_hash` are HMAC-SHA-256 with a dedicated secret (K4) |
| B12 | Redis failure fails closed: 503, no in-process fallback, no bypass |
| B13 | No grace-period machinery |
| B14 | The REQ-ACC-003 web deletion URL is deferred (conflicts with section 0.4) |
| B15 | One branch (`feature/p04-auth-security`), one PR, conventional commits |
| B16 | Export and its 512 KB conflict deferred |
| C9 | Phase 3 nullability kept; the application always writes `user.status`, `refresh_token.issued_at` and `refresh_token.expires_at`, and tests assert it |
| C11 | No speculative index; every Phase 4 query is served by an existing one |

## Blocking decisions (K1–K6)

| # | Decision |
|---|---|
| K1 | The API contracts below are approved |
| K2 | The error catalog and messages below are approved |
| K3 | A 409 on duplicate registration discloses that the email is registered. **Accepted as a documented Phase 4 risk**, bounded by 3 registrations per hour per IP. Login must still never disclose it |
| K4 | A dedicated secret, `IDENTIFIER_HASH_SECRET`, through a controlled section 39 amendment (v3.2, below) |
| K5 | Local Redis: **WSL2 + Ubuntu 24.04 + Redis 8.10.2**, installed manually by the developer. No Docker locally. CI uses the `redis:8.10.2` service container. The version is **provisional**, as PostgreSQL's is (ADR 0010, A1) |
| K6 | `argon2-cffi==25.1.0`, `PyJWT==2.15.0`, `redis==8.1.0`; `dio 5.11.1`, `flutter_secure_storage 11.2.0`, `json_annotation 4.12.0`, `json_serializable 6.14.1` (dev) |

K6 was checked on 2026-09-27: zero OSV advisories for each backend pin, and a dry-run
resolution of the mobile pins that adds packages and changes no existing lock entry.

| Package | Licence | Why the standard library or an existing dependency is not enough |
|---|---|---|
| `argon2-cffi` | MIT | The standard library has no Argon2; REQ-SEC-002 prefers Argon2id |
| `PyJWT` | MIT | Hand-written JWT parsing is a known source of algorithm-confusion flaws; PyJWT enforces an algorithm allow-list and required claims. HS256 needs no `crypto` extra |
| `redis` | MIT | Section 8.2 Redis; the maintained asyncio client, typed for strict mypy |
| `dio` | MIT | Section 8.1 HTTP client with interceptors and `CancelToken` |
| `flutter_secure_storage` | BSD-3-Clause | Section 8.1; REQ-FE-005 |
| `json_annotation`, `json_serializable` | BSD-3-Clause | Section 8.1 DTOs; `json_annotation` is already in the lock as a transitive dependency |

## Phase 4 decisions (D1–D18)

| # | Decision |
|---|---|
| D1 | The login limit uses one **composite IP + account** subject (section 9.6, read literally) |
| D2 | The client IP is the **socket peer only**. The application never parses `X-Forwarded-For`; trusting a proxy is ASGI-server configuration at deployment |
| D3 | `RATE_LIMIT_ENABLED` is required. It may be `false` **only in development**; staging and production refuse to start with it `false` |
| D4 | **Absolute** refresh lifetime: a rotated token inherits its predecessor's `expires_at`, so a session ends at most 30 days after sign-in |
| D5 | Every authenticated request loads the user by id and requires `status = active` (**database status check**), so a deletion request or a disabled account takes effect on the next request |
| D6 | `DELETE /auth/me` **requires the password** |
| D7 | The deletion request writes `purge_after = now + 30 days`, as section 47.1 says. No purge job exists yet; the lifecycle phase must ship before the first `purge_after` passes |
| D8 | An unexpected NULL in auth data is an **integrity fault** and fails closed: a token row with NULL `issued_at` or `expires_at` → 401 `AUTH_SESSION_EXPIRED`; a user with NULL `status` → 500. Both log `auth_integrity_fault`. NULL is never read as `active` |
| D9 | Alembic (`env.py`) and seed validation load **database-only settings**, so migrations never need auth secrets |
| D10 | Argon2id uses the **RFC 9106 profile** (t=3, m=64 MiB, p=4) if login p95 stays ≤ 300 ms, behind a concurrency semaphore. If it does not, work stops and the measured numbers are reported; the OWASP-minimum fallback is used only with the owner's approval |
| D11 | Email is checked **structurally**; no `email-validator` dependency |
| D12 | PostgreSQL connection failures on the request path → 503 `UPSTREAM_UNAVAILABLE`; asyncpg's connect timeout is **2 s** (its default is 60 s) |
| D13 | The Articles non-retryable error state offers **"Sign in"**. `ViewError` keeps its REQ-FE-003 shape (no error code), so the screen shows "Sign in" for every non-retryable error; on the Articles list the only reachable one is an expired session (ADR 0007). Revisit when detail screens make `notFound` reachable (Phase 5) |
| D14 | **"Sign out"** is an Articles app-bar action, with confirmation |
| D15 | `android:allowBackup="false"`. The release manifest also gains the INTERNET permission, which it lacks today |
| D16 | Redis tests use an **owned logical database** (`FLUSHDB` only there): the suite refuses a non-empty database without its marker key, and refuses the application's own `REDIS_URL` database |
| D17 | A **rejected** refresh signs the user out; a **transient** failure (offline, timeout, 5xx) keeps the credentials and surfaces a retryable error. No retry loop |
| D18 | Rate-limit windows use the **application clock**, injected in tests |

## API contracts (K1)

### Rules common to every endpoint

| Rule | Contract |
|---|---|
| C1 Envelope | Success `{"data": …, "meta": {}}`; error per section 9.2 `{"error": {"code", "message", "request_id", "details"}}`, message from the catalog |
| C2 `X-Request-ID` | An inbound value is kept only if it is 1–64 characters of `[A-Za-z0-9-_.]`; echoed on every response, errors included; on every log line |
| C3 Headers | HSTS, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and `Cache-Control: no-store` on every response |
| C4 Logging | One access line (method, path, status, latency, `error_code`, and `user_id_hash` once known). Bodies, query strings, headers, emails, passwords and tokens are never logged |
| C5 Input | JSON; unknown fields are rejected with 400 `VALIDATION_FAILED`. Only declared field names are echoed; an unknown field is reported as `field: "body"`, `issue: "contains a field that isn't allowed"`, never by its name. At most 20 details |
| C6 Rate-limit headers | `X-RateLimit-Limit`, `-Remaining`, `-Reset` (seconds, rounded up) on every response of a limited endpoint once the limiter has run, including 4xx; a 429 adds `Retry-After` |
| C7 Upstream | Redis or PostgreSQL unreachable or timing out → 503 `UPSTREAM_UNAVAILABLE`, without provider detail |
| C8 Bearer 401 | 401s from bearer-protected endpoints carry `WWW-Authenticate: Bearer` |
| C9 Timestamps | UTC ISO-8601 with `Z`, second precision |
| C10 Bearer token | `Authorization: Bearer <jwt>`, 1–2048 characters |

### Fields

| Field | Rule |
|---|---|
| `email` | Surrounding whitespace trimmed; 3–254 characters; exactly one `@`; local part 1–64; domain 1–253 with a `.` that is neither first nor last; no whitespace or control characters. Stored as given; uniqueness is case-insensitive (CITEXT) |
| `password` | Never trimmed or normalised. Register: 12–128 characters. Login and delete: 1–128 |
| `display_name` | Trimmed; 1–64 characters; no control characters; `null` allowed |
| `timezone_offset_minutes` | Integer, −720 to 840 |
| `refresh_token` | String, 1–2048 characters |

`UserProfile`:
`{"id": "uuid", "email": "…", "display_name": null, "timezone_offset_minutes": 0, "created_at": "…Z"}`

`TokenPair`:
`{"token_type": "Bearer", "access_token": "<jwt>", "expires_in": 900, "refresh_token": "<jwt>", "refresh_expires_in": 2591999}`

### Endpoints

| Endpoint | Auth | Request | Success | Errors | Rate limit |
|---|---|---|---|---|---|
| `POST /auth/register` | None | `email`, `password`, `display_name`? | **201** `UserProfile`. Writes `status = 'active'`, `timezone_offset_minutes = 0` and the Argon2id hash explicitly. Issues no tokens | 400; 409 `CONFLICT_EMAIL_ALREADY_REGISTERED`; 429; 503; 500 | 3/hour per IP, counted once the body passes validation |
| `POST /auth/login` | None | `email`, `password` | **200** `TokenPair`. Inserts a `refresh_token` row (`jti`, `issued_at`, `expires_at`, `user_agent_hash`); sets `last_login_at`; re-hashes if the Argon2 parameters changed | 400; 401 `AUTH_INVALID_CREDENTIALS` (identical for an unknown email and a wrong password); 403 `FORBIDDEN_ACCOUNT_DISABLED` / `FORBIDDEN_ACCOUNT_DELETION_PENDING` only after a correct password; 429; 503; 500 (D8) | 5/min and 20/hour per IP + account (D1), counted before the credential check, unknown emails included |
| `POST /auth/refresh` | Refresh token in the body | `refresh_token` | **200** `TokenPair`, rotated; `refresh_expires_in` is what remains of the absolute lifetime (D4) | 400; 401 `AUTH_TOKEN_INVALID`; 401 `AUTH_SESSION_EXPIRED` (expired, revoked, reused, or account not active); 429; 503 | 30/hour per user (`sub` of the verified token), checked before the database |
| `POST /auth/logout` | Bearer | `refresh_token` | **204**, no body. Denylists the access `jti` for its remaining lifetime; revokes the presented refresh token and every token after it in its chain. An invalid, expired or already revoked refresh token still yields 204 once the access token is denylisted | 400; 401; 403 `FORBIDDEN_NOT_PERMITTED` when a valid refresh token belongs to another user (no state change); 503 | None (no section 9.6 group) |
| `GET /auth/me` | Bearer | — | **200** `UserProfile` | 401; 503 | None |
| `PATCH /auth/me` | Bearer | `display_name`?, `timezone_offset_minutes`?, at least one. `email`, `password`, `status`, `id`, `user_id` → 400 | **200** `UserProfile` | 400; 401; 503 | None |
| `DELETE /auth/me` | Bearer + `password` (D6) | `password` | **202** `{"status": "deletion_requested", "deletion_requested_at": "…Z", "purge_after": "…Z"}`. Sets the status and both timestamps (D7), revokes every refresh token of the user and denylists the current access `jti` | 400; 401; 401 `AUTH_INVALID_CREDENTIALS` for a wrong password, counted in the login IP + account limit; 503 | Wrong passwords count against the login limit |

`GET /auth/me/export` is not built (B16). The readiness check for Redis is named
`cache`; when it is down, `/health/ready` reports `{"field": "cache", "issue": "down"}`
in the existing 503 envelope.

## Error catalog (K2)

| Code | HTTP | Message | Discloses account existence? |
|---|---|---|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | The email or password is incorrect. | No — identical for an unknown email and a wrong password; a dummy Argon2 check equalises timing |
| `AUTH_TOKEN_INVALID` | 401 | Please sign in to continue. | No |
| `FORBIDDEN_ACCOUNT_DISABLED` | 403 | This account has been disabled. | Only to a holder of the correct password |
| `FORBIDDEN_ACCOUNT_DELETION_PENDING` | 403 | This account is scheduled for deletion and can't be used. | Only to a holder of the correct password |
| `FORBIDDEN_NOT_PERMITTED` | 403 | You don't have permission to do that. | No |
| `CONFLICT_EMAIL_ALREADY_REGISTERED` | 409 | An account with this email already exists. | **Yes — accepted risk (K3)** |

Unchanged: `AUTH_SESSION_EXPIRED` (section 34 wording), `RATE_LIMITED`,
`VALIDATION_FAILED`, `UPSTREAM_UNAVAILABLE`, `INTERNAL_ERROR`.

`AUTH_TOKEN_INVALID` covers a missing or malformed `Authorization` header, a bad
signature, any algorithm but HS256 (including `none`), a wrong `type`, missing claims,
a non-UUID `sub` or `jti`, an unknown refresh `jti`, and a `sub` that does not match
the stored row. `AUTH_SESSION_EXPIRED` covers expired tokens, a denylisted access
token, a revoked or reused refresh token, and the access token of a user who is no
longer active.

Phase 2 finding #2: a framework 401 maps to `AUTH_TOKEN_INVALID` and a framework 403
to `FORBIDDEN_NOT_PERMITTED`, never to a 500; auth code raises `AppError` only and does
not use `HTTPBearer`. Phase 2 finding #1 is closed by rule C5.

The mobile catalog adds `invalidCredentials` (retryable), `accountDisabled` and
`accountDeletionPending` (not retryable) and `validationFailed` (retryable), with the
wording above; `AUTH_TOKEN_INVALID` and `AUTH_SESSION_EXPIRED` both map to
`authSessionExpired`, and unknown codes to `internal`.

## Security design

### Tokens

- **HS256** keyed by `JWT_SECRET`, at least 32 bytes and distinct from
  `IDENTIFIER_HASH_SECRET`. Claims are exactly `sub`, `jti`, `iat`, `exp`, `type`;
  no email, role, `iss` or `aud`.
- `JWT_ACCESS_TTL_SECONDS` must be 60–900; `JWT_REFRESH_TTL_SECONDS` must exceed it and
  be at most 2,592,000. Startup fails fast and names the variable, never its value.
- Verification: length ≤ 2048; `jwt.decode` with `algorithms=["HS256"]`, every claim
  required and zero leeway; then `type`, UUID `sub` and `jti`, `iat` not in the future,
  and `exp − iat` within the configured lifetime. An expired signature is
  `AUTH_SESSION_EXPIRED`; every other failure is `AUTH_TOKEN_INVALID`.
- Rotating `JWT_SECRET` needs a restart and signs everyone out (REQ-SEC-017 holds: no
  code change). Zero-downtime key rotation is deferred.

### Refresh rotation and reuse

`replaced_by` holds the successor's `jti`. A refresh, in one transaction: verify the
token; apply the limit by `sub`; lock the row by `jti`; reject an unknown row or a
`user_id` that differs from `sub`. A revoked row with `replaced_by` set is **reuse**:
every token from it forward is revoked, `auth_refresh_reuse_detected` is logged with
`user_id_hash`, and the answer is 401 `AUTH_SESSION_EXPIRED`. Otherwise the user must
be active; a successor is inserted with `issued_at = now` and the inherited
`expires_at` (D4); the used row gets `revoked_at` and `replaced_by`.

The family is revoked by a recursive query that follows `replaced_by` forward on the
unique `jti` index, capped at depth 50,000. Forward is enough: every earlier token was
already revoked when it was rotated. The chain is bounded by the absolute lifetime and
the 30-per-hour limit.

Accepted properties: two concurrent refreshes with one token count as reuse (the
client's single-flight refresh prevents it), and access tokens already issued stay
valid for at most the access lifetime after reuse is detected.

### Redis

- `redis.asyncio` with 1 s connect and socket timeouts and **retries disabled**
  (redis-py 8 otherwise retries 10 times with 5 s timeouts). Connections open lazily
  and close in the lifespan.
- Denylist: `cx:deny:<jti>`, `SET … EX` the token's remaining lifetime, checked with
  `EXISTS` on every authenticated request.
- Rate limits: `cx:rl:{<group>:<subject>}:<window_s>`; the braces keep a request's
  windows in one cluster hash slot.
- Any Redis error or timeout becomes 503 and is logged by exception type only (B12).

### Rate limiting

A sliding-window log in one atomic Lua script per request: for each window, drop
entries older than the window and count; if any window is full, record nothing and
return 429; otherwise record the request in every window and set each key to expire
one window after its last hit. Subjects are HMAC-SHA-256 of
`rl:login\0<ip>\0<casefolded email>`, `rl:register\0<ip>` and `rl:refresh\0<sub>`, so
no raw IP or email reaches Redis. The headers describe the window with the fewest
remaining (the longer window on a tie); `Retry-After` is the longest wait among the
windows that refused.

### Authorization

A `Principal(user_id, access_jti, access_exp)` is built only by the current-user
dependency: parse the bearer token, verify it, check the denylist, load the user, and
require `status = active` (D5). Every service method takes identity from the principal
(or, for login and refresh, from verified credentials); no route accepts `user_id`,
`id` or `sub` in the path, query or body. Logout checks that the refresh token's `sub`
and row both belong to the principal.

### Identifier hashing (B11, K4)

`HMAC-SHA-256(IDENTIFIER_HASH_SECRET, <purpose> ‖ 0x00 ‖ <value>)`, lowercase hex,
separately domain-labelled for `user_id`, the user agent and each rate-limit group.
Rotating the secret breaks log correlation across the rotation point, resets the
rate-limit windows once, and makes stored `user_agent_hash` values incomparable with
new ones (no Phase 4 feature compares them).

## Database

No migration. Every Phase 4 query uses an existing index: user by email
(`uq_user_email`), user by id (primary key), token by `jti` and each chain step
(`uq_refresh_token_jti`), and revoking a user's tokens
(`ix_refresh_token_user_id_expires_at`, leading `user_id`). Migrations 0001–0007 are not
edited. Tests use `constitutionx_v3_test`; the legacy `constitutionx_test` is never
touched, and the Phase 3 foreign-database guard stays.

## Mobile

- `core/network`: Dio at `API_BASE_URL + /api/v1`; a client-generated `X-Request-ID`;
  a debug-only log of method, path, status and latency (never headers, bodies or
  query strings); the auth interceptor; single-flight refresh on a separate Dio
  without the interceptor; error mapping.
- `core/security`: tokens in `flutter_secure_storage` under one key, `cx.session.v1`,
  iOS accessibility `first_unlock_this_device`. The CI grep forbids the preferences
  API's name anywhere in `lib/`, comments included, so the deprecated encrypted-
  preferences option is not used.
- `features/auth`: data, domain, application and presentation. Tokens are read before
  `runApp`, so no splash route. One redirect in `app_router.dart`: signed-out users go
  to `/sign-in`, signed-in users leave it; no `from` parameter.
- Sign-out always clears local credentials and user-scoped state (REQ-CACHE-010),
  whatever the server answers.
- In Phase 4 the only authenticated mobile call is logout; the interceptor is proven by
  tests until Phase 5 content calls use it.

## Local Redis setup (K5)

Docker is not used. In an administrator PowerShell, `wsl --install -d Ubuntu-24.04`,
reboot, create the Linux user; `wsl -l -v` must list the distribution as version 2. In
Ubuntu, `systemctl is-system-running` must report `running` or `degraded`. Then:

```bash
sudo apt-get update && sudo apt-get install -y lsb-release curl gpg
curl -fsSL https://packages.redis.io/gpg | sudo gpg --dearmor -o /usr/share/keyrings/redis-archive-keyring.gpg
sudo chmod 644 /usr/share/keyrings/redis-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/redis-archive-keyring.gpg] https://packages.redis.io/deb $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/redis.list
sudo apt-get update
V=6:8.10.2-1rl1~noble1
sudo apt-get install -y redis=$V redis-server=$V redis-tools=$V
sudo apt-mark hold redis redis-server redis-tools
PW=$(openssl rand -hex 32)
sudo sed -i "s/^# requirepass .*/requirepass $PW/" /etc/redis/redis.conf
sudo systemctl enable --now redis-server && sudo systemctl restart redis-server
redis-cli --no-auth-warning -a "$PW" ping
```

Redis binds to loopback with protected mode on; Windows reaches it at `127.0.0.1:6379`
through WSL localhost forwarding. A hex password needs no URL encoding. The
application uses logical database 0 and the tests database 15, through `REDIS_URL` and
the test-only `TEST_REDIS_URL` in the git-ignored `backend/.env`; neither value is ever
committed, printed or logged. WSL stops its VM when idle, so an Ubuntu window stays
open while testing; if Redis is unreachable, Redis tests fail — they never skip.

## Specification amendment (K4)

The next commit applies the reviewed v3.2 amendment to `docs/purpose.md`. REQ-DOC-005
requires a version bump and a change-log line for a changed MUST:

- the header becomes version 3.2, superseding v3.1, with a v3.1 → v3.2 change-log row;
- REQ-SEC-015 adds the identifier-hash secret to what must never be committed;
- REQ-OBS-003 requires `user_id` to be hashed with HMAC-SHA-256 keyed by
  `IDENTIFIER_HASH_SECRET`, and uses the same keyed hash for `user_agent_hash` and
  rate-limit identifiers;
- section 39 lists `IDENTIFIER_HASH_SECRET` and states that it is backend-only, at least
  32 bytes, distinct from `JWT_SECRET` and never sent to the app;
- section 43.2 adds it to the audited names.

Checksum before: `bbf66dfda942f006e2ca132a7d5c3c7d1d2808e5412c6d305818b3e72dc3dd54`.
Checksum after: `fb232d550edc20cd6f557d50993e8fa194c119e8284b6aba5e044eaab0bf8718`.

The code catches up in the same PR (REQ-DOC-005): `config.py` and `.env.example` gain
the variable, and the CI secret scan gains its name. `TEST_REDIS_URL` is test-only and
stays out of the specification, as `TEST_DATABASE_URL` does. The new error codes and
the contracts above are recorded here, as Phase 2 recorded its catalog additions, not
in the specification.

## Deferred to later phases

| # | Item | Resolve before |
|---|---|---|
| L1 | C1: reviewer accounts against purge | Any purge work |
| L2 | C8: notification-preference and analytics tables missing from section 10 | Purge |
| L3 | C2 export vocabulary; B16 export size | Export |
| L4 | Grace period and cancellation. Until then a pending account cannot sign in, so it cannot cancel | Account lifecycle phase |
| L5 | REQ-ACC-003 web deletion URL against section 0.4 | Play submission |
| L6 | REQ-ACC-002: `DELETE /auth/me` reachable from Profile in two taps | Profile UI |
| L7 | Device endpoints; REQ-NTF-003 push-token deletion on logout | Push notifications |
| L8 | Registration UI; until then accounts are created through the API | Testers without pre-created accounts |
| L9 | Email or password change, password reset, email verification | A specification update |
| L10 | Zero-downtime JWT key rotation | Production |
| L11 | Retention and cleanup of `refresh_token` rows | Production |
| L12 | Request-body size limit (no section 9.3 row for 413) | Phase 20 or deployment |
| L13 | Rate limits for logout and `/auth/me` (no section 9.6 group) | A specification update |
| L14 | Production Redis vendor, licence and TLS | Phase 23 |
| L15 | Trusted proxy addresses (D2) | Phase 23 |
| L16 | Idempotency store (section 9.5) | The first idempotent endpoint |

## Findings carried into implementation

- The release `AndroidManifest.xml` has no INTERNET permission; a release build could
  make no network call. Fixed with D15.
- `flutter_secure_storage 11.2.0` brings `jni` and native build hooks; the release build
  (CI stage 13) and a device run must prove it, with 10.x as the fallback.
- `PyJWT 2.15.0` was released on 2026-09-23, four days before this record, with no
  advisories.
- `app/services/` and `app/repositories/` hold only `.gitkeep`; they become packages.
- `AppTextField` needs autofill hints, a keyboard action, submit handling and an
  interactive suffix for the sign-in form.
- The section 9.6 per-IP limits can throttle legitimate users behind one shared
  address, such as a campus network. They are applied as written.
- `backend/app/domain/` stays empty, so its 90% coverage gate stays inactive.
- The Phase 4 PR is expected to touch about 110 files, above the section 41.4 guide of
  about 10; one PR was approved (B15).

## Consequences

- Phase 4 implementation may start only after this record and the v3.2 amendment are
  committed and implementation is explicitly authorized.
- Every endpoint, code and message is fixed here; a change to any of them is a new
  decision, not an implementation detail.
- ADR 0007 and ADR 0008 stay Accepted until the Phase 4 gate proves their exit
  conditions; this record is then updated with the measurements and evidence.
