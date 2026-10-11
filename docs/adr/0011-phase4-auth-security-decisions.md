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

## Results (Phase 4 gate, 2026-10-02)

Appended under ADR 0001 (append-only): nothing above this section has been edited.
Where an outcome differs from what the sections above anticipated, it is stated here.

- **Measured at:** `b07b7c5`; the backend is unchanged since `c9e2361`.
- **Evidence:** `docs/evidence/phase4/README.md`, committed in `ec59e74`.
- **CI:** run `36914630357` on `b07b7c5` (1,884 backend tests passed, 0 skipped) and
  run `36972899605` on `ec59e74`, both green across all six job groups.

### Gate outcome

| Gate | Result |
|---|---|
| §42: §32 auth tests pass, including refresh-reuse detection and revocation | **Met** (`tests/auth/test_refresh_reuse.py`, `test_refresh.py`, `test_logout.py`, `test_logout_failures.py`) |
| Phase 4 performance gate (§30.5) | **BLOCKED** |

The performance gate is blocked for two reasons, both measured on 2026-10-02:

1. **Sign-in screen frame timings.** 6 of 275 frames exceeded the 16.67 ms build
   budget: **2.18%**, against < 1% janky frames (§30.1). Raster: 2 of 274, 0.73%.
2. **ADR 0008 step 2.** No skeleton appears in the first frame after the transition
   to Articles. In six sign-ins the route was built offstage for one frame and its
   first visible frame already showed the empty state; a skeleton was never painted.

How the gate is unblocked is **not decided** by this record, and no fix is prescribed
here. Every other budget measured passes:

| Path | Budget | Measured |
|---|---|---|
| Auth endpoints, p95 at 8 concurrent | ≤ 300 ms | register 168.3 · login 158.7 / 147.3 / 185.7 (success / wrong password / unknown email) · refresh 58.6 · logout 114.7 · GET 39.3 · PATCH 44.0 · DELETE 190.0 ms |
| `/health/ready` p95, before → after Phase 4 | ≤ 300 ms | 4.67 / 2.90 → 3.32 / 4.09 ms (two interleaved rounds) |
| Cold start to the first meaningful screen | ≤ 3 s | signed out (release) worst 994 ms, mean 966.7 ms; signed in (profile) worst 2,032 ms, mean 1,490.2 ms |
| Sign-in → Articles, route push to first content | ≤ 400 ms | median 46.2 ms, worst 78.1 ms (six runs) |
| `flutter_secure_storage 11.2.0` on the device (F2) | works | the session survives cold starts, and sign-out clears it |

Not gated, and carried as observations: at 16 concurrent, successful and
wrong-password login (342.0 and 348.4 ms) and deletion (383.1 ms) exceed 300 ms, all
bound by Argon2 (to re-measure on production hardware, Phase 23). The signed-out cold
start is about 570 ms slower than Phase 1's 398 ms mean; the stored session is now
read before the first frame and the device was under load, and the causes are not
separated.

### D10: the Argon2id profile

D10 chose the RFC 9106 profile if login p95 stayed ≤ 300 ms. It could not: one
RFC 9106 verification alone took 616 ms at p95 with 8 concurrent, at the best
semaphore, in the Stage 3 benchmark (592 ms when re-measured on 2026-10-02). Work
stopped as D10 requires, and the owner approved S3-D2: the OWASP minimum profile
(t=2, m=19 MiB, p=1) behind a semaphore of 4 concurrent hashes. That is what ships:
one verification at 8 concurrent, p95 144.9 ms; login at 8 concurrent, p95 158.7 ms.
The D10 row above is unchanged.

### ADR outcomes

- **ADR 0007 is superseded by this record.** Its own exit conditions 1 and 2 are
  met, and this change is condition 3. Every applicable non-retryable error state has
  a real next action ("Sign in" on Articles, "Use a different account" on sign-in),
  and `mobile/test/widget/articles_screen_test.dart` replaced the Phase 1 tripwire
  with a test that requires the action ("a non-retryable error REQUIRES a next
  action").
- **ADR 0008 remains Accepted.** Steps 1 and 3 are met: measured on a physical
  mid-range device in a profile build, six runs, all within 400 ms. Step 2 is not met,
  so step 4, superseding it, is not done. The transition verification stays open.
- **ADR 0009 remains Accepted.** Under S11-D8 its accepted limitation is extended to
  Phase 4's new UI: no TalkBack walkthrough was performed, and no TalkBack result is
  claimed.
- **This record remains Accepted.** Its Context and Consequences expected ADR 0007
  and ADR 0008 to be superseded together at a passing gate. This section is appended
  with the gate blocked and ADR 0008 not superseded, under the owner's explicit
  exception to S11-D10 (below).

### Accessibility

- Verified on the device (semantics dumps): labels, roles and reading order on
  sign-in and Articles; 48 dp targets for "Show password", "Sign in", "Sign out" and
  "Check again"; the password field reported as a password field and shown masked.
- Verified by widget tests: focus order, the live-region failure message, 200% text
  in both themes, autofill hints, and no autocorrect or suggestions on credentials.
- 200% text was not verified on the device (MIUI refuses shell writes to system
  settings); it is covered by widget tests only.
- **Finding, not fixed:** the email and password fields have no accessible name of
  their own, because `AppTextField` draws its label as a separate text node.
- The sign-in failure text (error on background) has no contrast test; calculated
  from the tokens it is 7.61:1 in light and 10.91:1 in dark, against 4.5:1.

### Implementation decisions (S11-D9)

Every decision taken while implementing Phase 4 under this record, one line each, as
approved.

**Stage 3 — configuration, Redis, hashing, tokens, errors**

- **S3-D1** Stage 3's scope and its five-commit split, as proposed.
- **S3-D2** RFC 9106 failed the 8-concurrent budget; the OWASP minimum profile behind a
  semaphore of 4 is used instead (see D10 above).
- **S3-D3** A token with any claim beyond `sub`, `jti`, `iat`, `exp` and `type` is
  rejected.
- **S3-D4** Bounded field echo in validation errors: declared field names only, list
  indices 0–999, at most 20 entries, an unknown field reported as `body`.
- **S3-D5** D12's mapping lives in `get_db_session`, so only database work during a
  request can become 503; the exception list is the one the tests observed.
- **S3-D6** A malformed stored password hash verifies as false and logs
  `auth_integrity_fault`, so login answers 401 `AUTH_INVALID_CREDENTIALS`.
- **S3-D7** The backend catalog gained the six codes first; the mobile mirror followed
  in the mobile stage.
- **S3-D8** A primitive is wired into `create_app` only with its first endpoint.

**Stage 4 — rate limiter and denylist**

- **S4-D1** Denylist entries expire in milliseconds from the application clock
  (`PX = exp×1000 − now_ms`), with no write once expired; this replaces the "EX"
  detail above.
- **S4-D2** The denylist accepts only verified access-token claims.
- **S4-D3** Rate-limit headers: the binding window has the fewest remaining (ties go to
  the longer); `Reset` is the seconds until its oldest counted request leaves, rounded
  up; `Retry-After` is the longest wait among refusing windows, at least 1.
- **S4-D4** With limiting disabled (development only): no Redis call, no
  `X-RateLimit` headers, one start-up warning; the denylist is always on.
- **S4-D5** The client IP is the socket peer, IPv4-mapped IPv6 normalised, and a
  missing peer shares an `unknown` bucket; grouping IPv6 ranges is a later decision.
- **S4-D6** `user_id_hash` accepts only 64 lowercase hexadecimal characters; the log
  formatter drops anything else.
- **S4-D7** The limiter and denylist were wired only with their first endpoint; the
  request plumbing was wired but inactive.
- **S4-D8** `rate_limit_exceeded` logs the group name only, at WARNING; metrics wait
  for Phase 22.
- **S4-D9** The Lua script runs through `RedisClient.run()` (`register_script`); a
  script error is a Redis error, so 503.
- **S4-D10** Window entry ids are `<now_ms>:<random hex>`.

**Stage 5 — registration and sign-in**

- **S5-D1** Layers: route → `AuthService` → `auth_repo`; components built once in
  `create_app` and served by `core/deps`; the limiter is called in the route.
- **S5-D2** The service commits once at the end; an exception rolls back as the
  session closes.
- **S5-D3** A duplicate registration is caught by one `INSERT … ON CONFLICT ON
  CONSTRAINT uq_user_email DO NOTHING RETURNING`; the password is hashed first.
- **S5-D4** Strings must be encodable as UTF-8; "whitespace" means `str.isspace`,
  "control" means Unicode category Cc; lengths are in code points.
- **S5-D5** The email domain's dot rule is read literally: at least one dot that is
  neither first nor last.
- **S5-D6** At sign-in, `expires_in` and `refresh_expires_in` are `exp − iat` (900 and
  2,592,000); a refresh returns what remains.
- **S5-D7** Account status is checked only after a correct password, a NULL status
  included; `status` alone decides.
- **S5-D8** `user_id_hash` is recorded right after a successful password check (the
  200, both 403s and the D8 500), never on a 401 or at registration.
- **S5-D9** No new log events: the access line and the existing events record every
  outcome.
- **S5-D10** On a 200 only, one transaction committed before the response inserts the
  refresh row, sets `last_login_at` and rehashes if needed.
- **S5-D11** The dummy hash is computed once, at application start-up.
- **S5-D12** Auth tests start and end with an empty `user` table on the owned test
  database, set peer IPs through `ASGITransport(client=…)` and inject the limiter's
  clock through `app.state`.
- **S5-D13** Performance gate: login at 8 concurrent, p95 ≤ 300 ms, with a stop if
  missed.
- **S5-D14** Stage 5 in four commits.
- **S5-D15** The `refresh_token` row is written at sign-in, as K1 requires; rotation
  came in Stage 6.

**Stage 6 — refresh rotation and reuse**

- **S6-D1** `refresh_token` is a `SecretStr` and must be encodable as UTF-8.
- **S6-D2** A revoked row without `replaced_by` is a plain 401
  `AUTH_SESSION_EXPIRED`, with no family revocation.
- **S6-D3** A refresh by a disabled or deletion-pending account changes no state.
- **S6-D4** If the inherited expiry passes between verification and issuing the
  successor, the answer is 401 `AUTH_SESSION_EXPIRED`.
- **S6-D5** The successor row's `user_agent_hash` comes from the current request's
  User-Agent, as at sign-in.
- **S6-D6** `revoked_at` is the successor's `iat` on rotation and the application
  clock on reuse revocation.
- **S6-D7** `auth_refresh_reuse_detected` is logged at WARNING.
- **S6-D8** Refresh records `user_id_hash` once the locked row matches the verified
  `sub`.
- **S6-D9** `check_refresh` runs in the route, after verification and before the
  database; a test pins the order.

**Stage 7 — the current user and logout**

- **S7-D1** The current-user dependency was built in Stage 7, used by logout and a
  test probe; `/auth/me` followed in Stage 8.
- **S7-D2** `Principal` is a frozen value object: `user_id`, `access_jti`,
  `access_exp` and the verified access claims.
- **S7-D3** A valid `Authorization` header is exactly one header: the `Bearer` scheme
  (any case), one space, a 1–2,048-character token without spaces; anything else is
  `AUTH_TOKEN_INVALID`.
- **S7-D4** Authentication runs before body validation, so a bad bearer with a bad
  body is 401.
- **S7-D5** The dependency records `user_id_hash` once the token verifies, is not
  denylisted and its user exists, before the status check.
- **S7-D6** A valid token whose user no longer exists is 401 `AUTH_SESSION_EXPIRED`,
  with `WWW-Authenticate`.
- **S7-D7** At logout, a refresh token that does not verify, or an unknown row, gives
  204; another user's `sub` or row gives 403; otherwise the chain is revoked from it,
  even if already revoked or rotated, with no reuse log.
- **S7-D8** Logout locks and revokes the chain, writes the denylist, then commits; a
  Redis failure is 503 with a rollback; a commit failure after the denylist write is
  an accepted residual.
- **S7-D9** Logout's chain revocation uses the application clock.
- **S7-D10** Logout adds no log events.
- **S7-D11** `LogoutRequest` reuses S6-D1's validated `refresh_token` type.
- **S7-D12** `WWW-Authenticate` is exactly `Bearer`, on every 401 of the bearer path.
- **S7-D13** Two simultaneous logouts with one access token may both get 204; a later
  one gets 401.
- **S7-D14** A disabled or deletion-pending user cannot log out: 401
  `AUTH_SESSION_EXPIRED`.

**Stage 8 — `/auth/me`**

- **S8-D1** Stage 8 is the three `/auth/me` endpoints, backend only.
- **S8-D2** GET re-reads the user by id and requires an active session.
- **S8-D3** PATCH: presence is decided by the fields sent; `display_name: null`
  clears it; the timezone offset is a strict, non-nullable integer; `{}` is 400 with
  `field: "body"`.
- **S8-D4** PATCH is a conditional `UPDATE … WHERE status = 'active' RETURNING`; no
  match is 401; the last writer wins.
- **S8-D5** Every 401 from `/auth/me` carries exactly `WWW-Authenticate: Bearer`,
  DELETE's wrong password included.
- **S8-D6** DELETE calls `check_login` with the stored email before Argon2, so every
  attempt counts.
- **S8-D7** DELETE's write order; a denylist failure is 503 with a full rollback; a
  commit failure after the denylist write is an accepted residual, as S7-D8.
- **S8-D8** One application-clock `now`; `purge_after = now + 30 days`; times at
  second precision with `Z`.
- **S8-D9** DELETE neither rehashes nor logs a new event.
- **S8-D10** A refresh racing DELETE may leave one successor row unrevoked, unusable
  through D5; an accepted residual.
- **S8-D11** The code stays in `AuthService`, `AuthRepository` and the auth router.
- **S8-D12** Gates: p95 at 8 concurrent ≤ 300 ms for GET, PATCH and DELETE, with 1,
  8 and 16 concurrent reported.
- **S8-D13** DELETE's commit message: `feat(auth): add account deletion request`.
- **S8-D14** The DELETE route is two-phase: `service.account_email` →
  `limiter.check_login` → `service.request_deletion`.
- **S8-D15** The DELETE tests are four new `test_me_delete*` files.
- **S8-D16** A sign-in that read the account as active can commit after the deletion
  request; an accepted residual, covered by a test.
- **S8-D17** Malformed JSON with a bad bearer is 400 for DELETE too (framework parse
  order).
- **S8-D18** Rate-limit headers also appear on a 5xx after the limiter ran.

**Stage 9 — mobile networking and token storage**

- **S9-D1** Numbering: Stage 9 is plan commits 10–11, Stage 10 commit 12, Stage 11
  commits 13–14.
- **S9-D2** Plan commits 10 and 11 with the plan's exact messages.
- **S9-D3** A refresh is tried only for a bearer-carrying request answered 401 with
  `AUTH_SESSION_EXPIRED`, `AUTH_TOKEN_INVALID` or no readable envelope; never for
  `AUTH_INVALID_CREDENTIALS`, and never on sign-in, registration or refresh.
- **S9-D4** A refresh answered 401 or 400 is rejected; no answer, a timeout, a 5xx or a
  429 is transient, and a 429 maps to `rateLimited`.
- **S9-D5** Codes with no client mapping (`FORBIDDEN_NOT_PERMITTED`, `CONFLICT_*`,
  `METHOD_NOT_ALLOWED`) map to `internal`; a connection error or connect timeout to
  `offline`; send and receive timeouts to `upstreamUnavailable`; a bad certificate to
  `internal`; a cancelled request is not a displayable error.
- **S9-D6** The rotated pair is stored before the retry; if storage fails it is held
  for this run; a corrupt stored value means signed out, and the key is cleared.
- **S9-D7** F2 checked by the CI release build in Stage 9 and on the device in Stage
  11, where it passed.
- **S9-D8** 100% line coverage per new hand-written Dart file, plus the CI floors.
- **S9-D9** The local Flutter SDK was to be confirmed before implementation; its
  failing version check proved a transient network error, and 3.41.6 was confirmed.
- **S9-D10** A session generation counter discards a refresh result from a session
  that has ended.
- **S9-D11** `appConfigProvider`, which throws unless overridden, feeds
  `apiClientProvider`; `main.dart` wires it (Stage 10).

**Stage 10 — sign-in, the redirect guard and the ADR 0007 action**

- **S10-D1** Stage 10 is plan commit 12 only.
- **S10-D2** Two auth states, signed out and signed in; the plan's `restoring`,
  `refreshing`, `failure` and `authenticating` could never be observed.
- **S10-D3** A stored session whose refresh token has expired is cleared at start-up,
  and the app starts signed out.
- **S10-D4** Sign-out sends logout while the session is live, then clears in a
  `finally`; the Sign out action is disabled meanwhile.
- **S10-D5** A user-scoped provider list in `features/auth`, filled in by
  `main.dart`, is reset by Sign out, a forced sign-out and "Sign in".
- **S10-D6** The §34 offline message is used word for word on the sign-in screen; its
  "Showing saved content" is a recorded residual.
- **S10-D7** `AppTextField` gained optional `autofillHints`, `textInputAction`,
  `onSubmitted`, an interactive `suffix`, `autocorrect` and `enableSuggestions`.
- **S10-D8** `AppErrorState` gained an optional `retryIcon`, defaulting to refresh.
- **S10-D9** The sign-in, field-check and Sign out dialog copy, as approved.
- **S10-D10** The email is trimmed, never the password; both fields are kept after a
  retryable error; "Use a different account" clears the form and focuses the email; a
  discarded sign-in shows the internal error.
- **S10-D11** 100% line coverage per new hand-written file (S9-D8), `main()`'s own
  lines excepted.
- **S10-D12** A test file that would pass 400 lines may be split, and shared fakes
  added under `test/support/`, without a new stop.
- **S10-D13** Articles was left unchanged; Stage 11 reported which frame first shows
  content. Outcome: no skeleton is ever painted (gate reason 2 above).
- **S10-D14** The component gallery is unchanged.

### Stage 11 decisions

- **S11-D1** Two commits, each pushed on approval with CI green before the next. The
  owner amended commit 14's message to `docs(adr): update ADR 0011 with results;
  supersede ADR 0007`.
- **S11-D2** Evidence is a README, PNG captures under 2 MiB, UI-tree XML and timing
  JSON.
- **S11-D3** The device is the Phase 1 Xiaomi POCO M4 Pro; the development backend ran
  on the LAN, against the development database only.
- **S11-D4** Cold starts with `am start -W`; frame timings and the transition by an
  uncommitted device test in profile mode; the F2 check by hand, which that test drove
  because MIUI blocks adb input.
- **S11-D5** Report which frame first shows content; if no skeleton is ever shown,
  ADR 0008 is not superseded and the owner decides what follows.
- **S11-D6** All seven endpoints and `/health/ready` were re-measured in one session on
  the final backend.
- **S11-D7** Rate limits stayed on during measurement, with paced runs and varied
  client addresses.
- **S11-D8** ADR 0009's accepted limitation is extended to Phase 4's new UI.
- **S11-D9** Every implementation decision is recorded here, one line each.
- **S11-D10** Work stops before commit 14 if ADR 0008 fails. It did fail; the owner
  made an explicit exception so that this record is updated and ADR 0007 superseded,
  with ADR 0008 left Accepted.
- **S11-D11** The fixture accounts exist only in the development database.
- **S11-D12** The Phase 4 pull request is a separate approval, after commit 14 is
  green; it carries the numbers (REQ-PERF-005).
- **S11-D13** A gate miss stops the work, with no tuning or code change in Stage 11.

### Residuals and deferred items

- **Accepted races and API behaviour:** a commit failure after the denylist write
  (S7-D8, S8-D7); a refresh racing deletion (S8-D10); a sign-in racing deletion
  (S8-D16); malformed JSON answered before authentication (S8-D17); rate-limit headers
  on a 5xx (S8-D18); a duplicate registration discloses that the email exists (K3);
  access tokens outlive a reuse detection by up to 15 minutes (plan F5); a legitimate
  concurrent refresh counts as reuse (plan F6); per-IP limits can throttle a shared
  network (plan F14); the K2 wrong-password message mentions "email", although DELETE
  takes only a password; some proxies strip DELETE bodies (K1, D6); DELETE's
  wrong-password 401 carries the challenge, so clients must decide by error code
  (S8-D5).
- **Performance:** the 16-concurrent figures above; Argon2 waits hold a database
  connection (production pool sizing).
- **Mobile:** after a failed rotation write a cold start may sign the user out
  (S9-D6); the refresher tolerates a storage-clear failure; a sign-out while offline
  leaves the server session valid until it expires; if logout and the storage delete
  both fail, a cold start may restore a live session; the S10-D6 offline wording;
  `AppIconButton` stretches when its width is bounded; the unnamed text fields and the
  untested error-on-background contrast above.
- **Housekeeping:** `backend/app/services/auth_service.py` is at 402 of 500 lines;
  `develop` (`1468365`) predates Phase 4's `hide_input_in_errors`, so a settings
  validation error there echoes its input (in Stage 11: the development database's
  port and name, no password).
- **Deferred:** L1–L16 above; no purge job yet (D7); D13 to revisit when `notFound`
  becomes reachable (Phase 5); the Articles repository swap (ADR 0006).

## Results addendum (remediation, 2026-10-02)

Appended under ADR 0001 (append-only): nothing above this section has been edited.
It records what followed the blocked gate above. Each statement is marked by its
evidence: **observed** on the Phase 1 device (POCO M4 Pro, Android 13, 90 Hz,
profile build), **tested** by automated tests in this repository, or **derived**
from the Flutter 3.41.6 SDK source and not measured.

- **Code:** `e2f675a` (splash factory) and `2e15c8e` (Articles first-frame tests);
  no other application change. Local verification: 310 Flutter tests passed,
  0 skipped.
- **Measurement protocol:** a temporary copy of the Stage 11 harness, never
  committed, with the traced sign-in sequence byte-identical to Stage 11's; one
  trace per fresh install, semantics on, no warm-up, the six transition sign-ins
  skipped, and `--endless-trace-buffer`. The default ring buffer was found to
  drop the start of a long trace. Raw traces were not retained; the figures below
  come from the run reports.

### Reason 1: sign-in screen frame timings

- **Diagnosis (observed, before the change):** 15 valid runs in three groups of
  five. Semantics on, cold: 1 of 1,899 frames over 16.67 ms (0.05%). Semantics
  off, cold: 0 of 2,012. Semantics on, after two keyboard warm-ups: 0 of 1,763.
  Stage 11's five-frame keyboard cluster did not recur, and no code was changed
  for it. In all 15 runs the first "Show password" tap compiled InkSparkle's
  runtime shader (`ink_sparkle.frag`), with a 29–62 ms raster frame in 13.
- **Change:** `AppTheme` uses `InkRipple.splashFactory`, which needs no runtime
  shader (`e2f675a`; tested in `mobile/test/widget/app_test.dart`).
- **Result (observed, `e2f675a`):** 5 valid runs of 5; **0 of 1,749 frames over
  16.67 ms**, 0.00% in every run; worst UI frame 14.57 ms; no raster frame over
  16 ms (worst 7.82 ms); no `ink_sparkle.frag` load and no runtime-stage pipeline
  compile in any run. **Reason 1 is resolved.**

### Reason 2: ADR 0008 step 2

- **The literal requirement (observed):** step 2 asks for a skeleton in the first
  frame after the transition. In 6 of 6 Stage 11 sign-ins the Articles route was
  built offstage for one frame and its first onstage frame showed the empty
  state. The skeleton was never built, not only never painted: the bound
  `EmptyArticleRepository` (ADR 0006) answers before the next frame, so the
  Loading state never coincides with a frame. **Step 2 was not observed and is
  not claimed.**
- **What that frame shows instead (observed and tested):** the first onstage
  Articles frame is never a blank body; with the bound repository it shows the
  empty state (6 of 6 device runs; the second test in
  `mobile/test/integration/articles_first_frame_test.dart`).
- **The loading case (tested):** when the repository takes time to answer, held
  open by the test through `articleRepositoryProvider` (the ADR 0006 seam), the
  first onstage Articles frame after a real sign-in and redirect already shows the
  skeleton in `ViewLoading`, the repository is called once, and the skeleton gives
  way to the content when the answer arrives (the first test in the same file).
  No production code was changed for this, and no delay or minimum loading time
  was added.
- **The transition as the user sees it (derived, not measured):** Android's page
  transition (`FadeForwardsPageTransitionsBuilder`, 450 ms) keeps the incoming
  page fully transparent until about 56 ms and opaque from about 112 ms, and the
  Navigator keeps the sign-in page in place until the push completes. The first
  onstage frame is therefore not yet visible, and the step 1 figures above
  (median 46.2 ms, worst 78.1 ms) time the first onstage frame, not first paint.
  Both readings stay within 400 ms.
- **ADR 0008's premise:** it says the screen "renders a layout-matched skeleton
  the moment it builds". As implemented, the screen renders nothing in its first
  frame (Initial) and the skeleton from the frame after, while loading lasts. On a
  signed-in cold start, which has no transition, that first frame is a blank body
  for one frame (from the code; not measured). Recorded as a residual.
- **Carried to Phase 5:** step 2 is to be observed on a physical device at the
  first gate where Articles loads through a repository that takes time, expected
  with the ADR 0006 swap, together with a re-measurement of step 1 to first paint.
  The requirement itself (section 30.1, REQ-UIX-008) is unchanged.

### Gate outcome (addendum)

**Owner decision:** the Phase 4 performance gate (section 30.5) is **closed by
explicit exception**, not by a pass of ADR 0008 step 2. Reason 1 is resolved by
measurement. Reason 2 is **not claimed as passed**: its literal requirement could
not be observed while the bound repository answers before any frame. The first
onstage Articles frame is observed and tested not to be blank, and the loading
case is covered by the new integration test
(`mobile/test/integration/articles_first_frame_test.dart`). Physical-device
verification of step 2 remains required in Phase 5, as above. This is an exception
to ADR 0008's "That phase gate must", recorded in the same form as the S11-D10
exception above. It differs from the Context and Consequences above, which
expected ADR 0008 to be superseded at this gate.

### ADR outcomes (addendum)

- **ADR 0008 remains Accepted.** Step 2 was not observed and step 4 is not done;
  its verification is carried to Phase 5 as above.
- **This record remains Accepted.**

## Addendum: account deletion cancellation (2026-10-11)

Appended under ADR 0001 (append-only): nothing above this section is edited. Recorded
in Phase 6 on branch `feature/p06-learn`, while the implementation was still
uncommitted: it has passed the authorised auth and Redis suites locally, but not yet
CI. This addendum supersedes only the earlier exclusion of "the grace period and
cancellation" (Scope, **Out**). Every other decision of this record stands, including
B2 and B3, D5 to D7, the S8 residuals and the error catalog. Purge is still not built:
ADR 0010 C1 continues to block it (B3, L1), and D7's requirement that it ship before
the first `purge_after` passes still applies.

### Contract

| Item | Contract |
|---|---|
| Endpoint | `POST /api/v1/auth/deletion/cancel` (§47.1: "the user MAY cancel by signing in and confirming") |
| Authentication | None. The deletion request revoked every session, so the account proves itself with its credentials. The request carries no bearer, and a 401 never leads to a refresh (S9-D3) |
| Request | `CancelDeletionRequest`: `email`, `password`. The same fields and rules as `LoginRequest` (K1); unknown fields are 400 |
| Success | **200** `{"data": TokenPair, "meta": {}}`: a new session, as from login |
| Rate limit | The sign-in limit (5 per minute and 20 per hour per IP + account email), shared with `POST /auth/login`. It counts every attempt, unknown emails included, before any password work |
| Refusals | 400 `VALIDATION_FAILED`; 401 `AUTH_INVALID_CREDENTIALS`, identical for an unknown email and a wrong password, after one Argon2 verification either way; 409 `CONFLICT_INVALID_TRANSITION` for an account already active; 403 `FORBIDDEN_ACCOUNT_DISABLED`; 403 `FORBIDDEN_ACCOUNT_DELETION_PENDING` once the window has passed; 429 `RATE_LIMITED`; 503 `UPSTREAM_UNAVAILABLE`; 500 `INTERNAL_ERROR` for missing account data |
| Disclosure | No status is told before a correct password. Past the window the answer says only that the account is still scheduled for deletion, never that a purge has started |

No new error code is added: the refusals reuse the K2 and section 34 codes.

### Deadline

Restoration is allowed only while `now < purge_after`; at `purge_after` itself it is
too late. `now` is the application clock, the same clock that wrote `purge_after`
(D7, S8-D8). It is read **after** the account row is locked, so a request that waited
on that lock across the deadline is too late.

### Transaction and locking

- Cancellation verifies the password with no lock held, then locks the account row
  `FOR UPDATE` until it commits. In that one transaction, it:
  - restores the account (status `active`, `deletion_requested_at` and `purge_after`
    cleared), in a statement that matches only a still-pending account inside its
    window;
  - revokes every refresh token still live. The S8-D10 and S8-D16 residuals could
    leave one, harmless only while the account was not active;
  - starts the new session;
  - writes the Redis boundary (below) before the commit.
- **Login** now reads its account `FOR KEY SHARE`, held from that read to its commit.
  - That lock conflicts only with `FOR UPDATE`. A restoration therefore waits for
    every sign-in already under way, and that sign-in's tokens are then revoked and
    covered by the boundary.
  - Sign-ins, profile writes and deletion requests take `FOR NO KEY UPDATE`, so they
    still do not wait on one another.
  - The clause is pinned by a test, because SQLAlchemy renders
    `with_for_update(key_share=True)` alone as `FOR NO KEY UPDATE`.
- **Refresh** is unchanged. It holds its token row `FOR UPDATE` to the commit, and a
  deletion's revocation waits on that row. A refresh begun before a deletion
  therefore commits before that deletion can, and so before any restoration.
- Lock order is the account row, then token rows.
- A purge, once built, must lock the account `FOR UPDATE` under its own eligibility
  condition (`status = 'deletion_requested' AND purge_after <= now`), re-checked once
  the lock is granted, on the same clock. The tests use a transaction of that shape;
  they do not verify a purge job, which does not exist.

### Access-token boundary (Redis)

- Access tokens carry whole-second `iat` and no session id (Security design, Tokens), so an old token can
  share the new session's second. With clocks differing between instances, an old
  token can even be stamped later than the new one.
- A restoration writes `cx:deny-before:<user id> = "<second>:<jti>"`, where:
  - `second` is the later of the new access token's `iat` and the account's latest
    refresh-token issue time. Every access token is issued with a refresh token, no
    later than it;
  - `jti` is the new access token's.
- From then on, an access token of that account is refused if its `iat` is at or
  before `second`, unless its `jti` is the one recorded.
- The authentication check reads this key together with the single-token denylist
  entry, in one round trip.
- One Lua script writes it atomically:
  - it never replaces a later boundary with an earlier one; a refused write leaves
    the key and its expiry untouched;
  - it never shortens the key's expiry;
  - at an equal second, the later write's token is the one kept.
- **Expiry.** A covered token is valid only before `second + L`, where `L` is the
  configured access lifetime and verification has no leeway. The key is kept for
  `second − first.iat + L + 1 + 60` seconds: until at least `second + L + 61` on the
  restoring instance's clock.

### Failure across PostgreSQL and Redis

The two share no transaction, and none is claimed.

- **Redis failure:** the boundary write fails before the commit, so the transaction
  rolls back. The account stays pending and the response is 503.
- **Commit failure after the boundary write:** no token reaches the caller, the
  restoration and the new refresh row roll back, and the boundary remains. It refuses
  only tokens the still-pending account could not use anyway.

### Assumptions

- Every instance's clock, and Redis's, is within **60 seconds**
  (`CLOCK_SKEW_SECONDS`) of the clock that issued the restoration's token.
- Redis keeps the boundary key for its full lifetime, as B12 already assumes for the
  denylist.
- Beyond either assumption, protection is not claimed.

### Known limitation: legitimate-session rejection

A legitimate access token of the account issued at or before the boundary second is
also refused:

- a sign-in elsewhere, or a refresh of the new session, inside the restoration's own
  second;
- or one stamped later than that second by a clock that runs ahead.

**Client behaviour:** the client refreshes once and retries once (S9-D3); that retry's
401 is final. The user then sees "Your session expired. Please sign in again." and
must sign in again, which works once the boundary second has passed. No old token is
ever revived.

Removing this would need a session-generation identity in the token, which means a
schema and token-format change. That is not decided here.

### Mobile

- A sign-in answered `FORBIDDEN_ACCOUNT_DELETION_PENDING` explains restoration and
  offers "Restore my account". An explicit confirmation dialog appears before
  anything is sent.
- The credentials come only from the on-screen fields: never stored, logged or put
  in a route.
- Only the freshly issued tokens are installed, after every user-scoped provider is
  reset (REQ-CACHE-010).
- A 409 (the account already restored, after a lost answer) falls back to signing in
  with the same credentials.
- Past the window, the screen says the account can no longer be restored.
- The deletion screen, its confirmation and its receipt say the account can be
  restored by signing in before the purge date.

### Audit

Success logs `auth_deletion_cancelled` after the commit, with the request's
`user_id_hash` (REQ-OBS-002, REQ-OBS-003) and no credential or email. That log event
is the audit record. There is no durable audit store: section 10 defines none, and
adding one would be a specification change.
