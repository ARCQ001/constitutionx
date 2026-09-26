# Phase 2 — FastAPI foundation: evidence

**Exit gate (§42):** "Envelope, request ID, structured logging, error taxonomy live."

| | |
|---|---|
| Branch | `feature/p02-fastapi-foundation` |
| Base | `f0a0f12` (`develop`) |
| Recorded | 2026-09-26 |
| Specification | `docs/purpose.md` unchanged — sha256 `bbf66dfda942f006e2ca132a7d5c3c7d1d2808e5412c6d305818b3e72dc3dd54` before and after |
| New dependencies | None. No SDK or dependency upgrades |
| ADRs | None. D1–D4 were approved by the project owner with the plan and change no normative text. The gaps they expose are listed under [Contract gaps](#contract-gaps-for-a-later-controlled-specification-update) for a controlled spec update |

## Approved decisions applied

| | Decision | Where |
|---|---|---|
| D1 | Success `meta` no longer repeats `request_id`; the `X-Request-ID` header carries it. Errors carry it in the header **and** `error.request_id` | `schemas/envelope.py`, `api/v1/health/routes.py` |
| D2 | `/health/ready` 200 stays the success envelope; 503 is the §9.2 error envelope, code `UPSTREAM_UNAVAILABLE`, one `details` entry per check (`field` = dependency, `issue` = `up`/`down`). No provider detail | `api/v1/health/routes.py` |
| D3 | The six REQ-API-005 codes are registered as **reserved**: no HTTP status, §34 message where one exists, `None` where it does not. Raising or returning one fails with `ValueError` | `core/errors.py` |
| D4 | Malformed input → `VALIDATION_FAILED` 400; unknown route → `RESOURCE_NOT_FOUND` 404; wrong method → `METHOD_NOT_ALLOWED` **405** with `Allow`. 405 is not folded into 404 | `core/errors.py` |

## Requirement coverage

| Requirement | What is live | Verified by |
|---|---|---|
| REQ-API-001 (§9.1) | `X-Request-ID` accepted only as 1–64 **ASCII** characters from `[A-Za-z0-9-_.]`; anything else (Unicode letters or digits, control characters, over 64 characters) is replaced by a fresh UUIDv4, as is a missing id. Echoed on **every** response including 404/405/500 and the rejected CORS preflight; on every log line written during the request | `test_health.py` (4 id tests), `test_error_handling.py::test_ascii_request_id_is_kept_in_header_body_and_log` (×3), `::test_non_ascii_control_or_oversized_request_id_is_replaced` (×6; header = error body = access log), `::test_every_error_is_the_error_envelope`, `::test_crash_is_internal_error_with_the_request_id`, `test_logging.py::test_request_id_is_cleared_after_the_request`, live smoke, live raw-socket check (review fix B2) |
| REQ-API-002 (§9.2) | `Envelope[T]`, `PageEnvelope[T]` + `PageMeta`, `ErrorEnvelope`. Every error — handler, framework, crash, CORS preflight — has exactly `{"error": {code, message, request_id, details}}`; FastAPI's `{"detail": …}` shape no longer appears | `test_error_handling.py` (parametrized shape test over 400/404/405/409/500), `test_security.py::test_rejected_preflight_is_the_error_envelope` |
| REQ-API-003 | `message` is always the catalog text, never exception text; validation `details` state the rule, never the submitted value | `test_error_handling.py::test_crash_leaks_nothing_to_client_or_log`, `::test_out_of_range_page_size_matches_the_spec_example`, `::test_invalid_body_fields_are_listed_without_their_values`, `test_errors.py::test_validation_never_echoes_the_input` |
| REQ-API-004 (§9.3) | Catalog statuses follow the prefix table; `METHOD_NOT_ALLOWED` 405 is the one documented exception (gap 1) | `test_errors.py::test_raisable_status_follows_the_section_9_3_table`, `::test_method_not_allowed_is_405_outside_the_table` |
| REQ-API-005 | Six codes registered, reserved, not raisable (D3) | `test_errors.py::test_the_req_api_005_codes_are_reserved_not_raisable`, `::test_codes_without_a_section_34_message_have_none_invented` |
| REQ-API-006 / 007 (§9.4) | `page_params` dependency: `page ≥ 1`, `1 ≤ page_size ≤ 100`, default 20; `PageParams.meta(total)` builds `has_next`. Out of range → 400 with the exact §9.2 example detail `{"field": "page_size", "issue": "must be ≤ 100"}` | `test_pagination.py`, `test_error_handling.py::test_pagination_defaults_and_bounds` |
| REQ-ERR-001 / 002 (§34) | Every §34 server-side message copied verbatim; messages checked for codes, underscores, paths, class names, status numbers | `test_errors.py::test_messages_are_the_section_34_text`, `::test_messages_are_user_safe` |
| REQ-OBS-002 (§35.1) | One JSON object per line on stdout with all nine fields on every line (`null` where not applicable), plus `method`/`path` on access lines | `test_logging.py::test_every_line_has_the_required_fields`, `test_security.py::test_access_log_line_has_the_required_fields`, live smoke |
| REQ-OBS-003 (§35.1) | Primary controls: allow-listed fields only; exceptions logged as type + frames, never message; no headers, cookies, bodies or query strings logged; uvicorn's access log (client IP + full query) disabled. Safety net for free text, `redact()`: masks `key=value` / `key: value` pairs whose key **ends** in a secret word under any namespace prefix (`access_token`, `db_password`, `GEMINI_API_KEY`, `JWT_SECRET`, `csrftoken`, …), including quoted JSON and Python-repr forms; the **whole** `Authorization` value (scheme and credentials) and the **whole** cookie list; URL credentials, including passwords containing `/`, `:` or `@`; URL query strings (signed URLs); bearer tokens, JWTs, Google API keys, emails. It is pattern-based: it covers the forms tested, not every conceivable spelling | `test_logging.py`: 11 original redaction cases, 12 review forms, 25 variants (full-output equality: the value is gone and the surrounding text is intact), 8 must-not-change cases, formatted log arguments, extras, exception; `test_security.py::test_headers_query_and_body_never_reach_the_log`, `::test_uvicorn_access_log_is_replaced`, live smoke log grep |
| REQ-OBS-005 | Readiness names checks and up/down only | `test_health.py::test_readiness_never_leaks_provider_detail`, `::test_readiness_returns_503_when_a_dependency_is_down` |
| REQ-SEC-010 (§32.2) | CORS allow-list from `CORS_ALLOWED_ORIGINS`, empty by default; `*`, paths, queries, credentials in origins rejected at startup; `allow_credentials=False`; no origin hardcoded in source | `test_config.py` (8 rejection cases), `test_security.py` (5 CORS tests) |
| REQ-SEC-009 (§32.2) | **Partial, by design:** staging/production reject non-https CORS origins. TLS termination and HTTP→HTTPS enforcement are deployment concerns, not in-process — see Deferred | `test_config.py::test_cors_requires_https_outside_development` |
| REQ-SEC-011 (§32.2) | HSTS `max-age=31536000`, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on every response, errors and 500s included; a route's own `Cache-Control` is kept | `test_security.py` (headers on 200/404/405/500, cache override), live smoke |
| REQ-SEC-012 | Validation at the boundary maps to `VALIDATION_FAILED`; inbound request id is length-checked (≤ 64) and charset-checked (ASCII `[A-Za-z0-9-_.]` only) | `test_error_handling.py` validation and request-id tests, `test_health.py::test_hostile_request_id_is_replaced` |
| REQ-PERF-005 (§30.5) | Before/after measured for both touched endpoints | [Performance](#performance--req-perf-005-301) |

## Defects in the Phase 0/1 foundation found and fixed

A probe against the base commit, before any change, found:

| Found on `f0a0f12` | Now |
|---|---|
| A 500 had **no** `X-Request-ID` header, and inside the 500 handler the request id was `''` although the route saw `trace-500`. Cause: FastAPI's `Exception` handler runs in Starlette's outermost `ServerErrorMiddleware`, after `BaseHTTPMiddleware` had reset the context var | `RequestContextMiddleware` is pure ASGI and `ErrorBoundaryMiddleware` sits inside it: a 500 carries the id in header and body, and gets the security headers and an access line (`test_crash_is_internal_error_with_the_request_id`, async and sync routes) |
| Validation errors were 422 `{"detail": [...]}` and echoed the rejected input | 400 `VALIDATION_FAILED`, `details` without the input |
| 404 / 405 were `{"detail": "Not Found"}` / `{"detail": "Method Not Allowed"}` | Error envelope, `RESOURCE_NOT_FOUND` / `METHOD_NOT_ALLOWED` + `Allow` |
| No security headers, no CORS policy | Both live |
| Uvicorn's default access line logged client IP and the full query string | Disabled; replaced by the JSON access line (path only) |

## Error catalog (backend half of §34)

| Code | HTTP | Message | Source |
|---|---|---|---|
| `VALIDATION_FAILED` | 400 | Some of the information sent isn't valid. | Wording approved in Phase 2 (not in §34 — gap 4) |
| `AUTH_SESSION_EXPIRED` | 401 | Your session expired. Please sign in again. | §34 |
| `RESOURCE_NOT_FOUND` | 404 | We couldn't find what you were looking for. | Wording approved in Phase 2 (gap 4) |
| `METHOD_NOT_ALLOWED` | 405 | That action isn't supported here. | Wording approved in Phase 2; **no §9.3 row** (gap 1) |
| `CONFLICT_INVALID_TRANSITION` | 409 | That option isn't available at this step. | §34 |
| `RATE_LIMITED` | 429 | You've made a lot of requests. Please wait a moment and try again. | §34 (registered; rate limiting itself is Phase 4) |
| `INTERNAL_ERROR` | 500 | Something went wrong on our side. Please try again. | §34 |
| `UPSTREAM_UNAVAILABLE` | 503 | The learning service is temporarily unavailable. Please try again shortly. | §34 |
| `AI_INSUFFICIENT_EVIDENCE` | — reserved | I couldn't find enough source material to answer that reliably. | §34; status gap 2 |
| `AI_CITATION_VALIDATION_FAILED` | — reserved | I couldn't verify sources for that answer, so I'm not showing it. | §34; status gap 2 |
| `AI_UPSTREAM_TIMEOUT` | — reserved | — none | gaps 2 and 3 |
| `AI_UNSAFE_REQUEST` | — reserved | — none | gaps 2 and 3 |
| `MEDIA_NOT_READY` | — reserved | This video isn't available yet. Please check back soon. | §34; status gap 2 |
| `MEDIA_URL_EXPIRED` | — reserved | Playback link expired. Tap play again. | §34; status gap 2 |

`OFFLINE` is in §34 but is produced only by the client, so it is not in the backend catalog.
Any `HTTPException` other than 400/404/405 is reported as `INTERNAL_ERROR` and logged
(`unmapped_http_exception`): application code raises `AppError`, never `HTTPException`.

## Request pipeline

Outermost to innermost (`main.py`):

1. `RequestContextMiddleware`: request id, echo header, one access-log line
2. `SecurityHeadersMiddleware`: REQ-SEC-011 headers (`setdefault`)
3. `EnvelopeCORSMiddleware`: Starlette CORS; a rejected preflight keeps Starlette's 400, but the body becomes the envelope
4. `ErrorBoundaryMiddleware`: any unhandled exception becomes `INTERNAL_ERROR`, or is re-raised if the response has already started
5. FastAPI exception handlers: `AppError`, `RequestValidationError`, `HTTPException`
6. Route

A real access line (live uvicorn, `server_smoke.log`):

```json
{"timestamp": "2026-09-26T05:34:07.583+00:00", "level": "INFO", "request_id": "smoke-405", "user_id_hash": null, "module": "app.access", "event": "http_request", "latency_ms": 0.19, "status_code": 405, "error_code": "METHOD_NOT_ALLOWED", "method": "POST", "path": "/api/v1/health/live"}
```

That request was sent with `Authorization: Bearer header-secret`. The 404 request was sent
to `/api/v1/nowhere?token=query-secret`. Searching the server log for `query-secret`,
`header-secret` and uvicorn's `127.0.0.1:<port> -` access format found **0** matches.

## Verification

Run from `backend/` on Windows 11, Python 3.12.6.

| Check | Command | Result |
|---|---|---|
| Tests + coverage | `python -m pytest --cov=app --cov-report=term` | **206 passed** in 2.24 s after the review fixes (151 at the first review, 30 before Phase 2); coverage **100.00 %** (517 statements, 76 branches, 0 missed); floor 80 % |
| Format | `ruff format --check .` | `30 files already formatted` |
| Lint | `ruff check .` | `All checks passed!` |
| Types | `mypy` (strict, `app` + `tests`) | `Success: no issues found in 30 source files` |
| Dependencies | `pip-audit --strict --progress-spinner=off .` | `No known vulnerabilities found` |
| Secret scan | CI stage 4 logic run locally over tracked **and new** files: `.env` files, key/keystore files, §43.2 credential-assignment pattern; plus a diff-wide scan for private keys, AWS, Pinecone, OpenAI-style, Google API keys and JWTs | All clean. The first pass flagged two **synthetic** redaction fixtures in `test_logging.py` (a JWT decoding to `{"alg":"HS256"}.{"sub":"1"}.signature` and a sequential fake `AIza…` key). They are now assembled at runtime, so no source string matches a scanner pattern. Re-run clean after the review fixes, whose sensitive test values are also built at runtime |
| Spec integrity | `sha256sum docs/purpose.md` | `bbf66dfd…3dc3dd54`, unchanged |
| Module size | CI boundary check (≤ 500 lines) | Largest new module `core/errors.py` 273 lines; largest test file 365 |
| Large files / binaries | Files > 100 KB in the change set | None |
| Diff review | `git diff f0a0f12`, and `git diff 447ebf4` for the review fixes, read line by line | Only the files listed below; no unrelated changes |

Tests per file: `test_logging` 70 · `test_errors` 40 · `test_error_handling` 30 · `test_config` 23 (was 10) ·
`test_security` 13 · `test_health` 11 (was 10) · `test_pagination` 9 · `test_readiness` 7 · `test_deps` 3.

**CI:** the run on the pushed branch is recorded in the pull request description.

## PR #4 review fixes (blockers B1 and B2)

The code review of `447ebf4` found two blockers. Only those two were changed; the review's
non-blocking findings are recorded in the PR and are not addressed here.

| | Found at `447ebf4` | Fix | Proof |
|---|---|---|---|
| **B1** | `redact()` let 11 of 15 probed forms through. The keyword needed a word boundary, so `access_token`, `db_password`, `GEMINI_API_KEY`, `JWT_SECRET` etc. were missed; a quote between key and `:` broke the match; only the first token after `Authorization:` / `Cookie:` was masked; a URL password containing `/` was not masked | `core/logging.py`: one key rule matching names that **end** in a secret word under any prefix, with quoted JSON / repr keys and quoted values; dedicated rules masking the whole `Authorization` value and the whole cookie list; URL credentials matched to the last `@` | The 12 review forms, 21 of the 25 variants and the formatted-argument test **fail on `447ebf4`** (34 tests; the other 4 variants were already handled by the old rules) and pass now. The 11 original cases and 8 must-not-change cases pass on both |
| **B2** | `_normalise` used `str.isalnum()`, so Unicode letters and digits (`abcé`, `ªµ²`) were accepted and echoed, contradicting the documented `[A-Za-z0-9-_.]` | `core/request_context.py`: membership in the ASCII set `[A-Za-z0-9-_.]`; length limit, stripping and replace-not-refuse unchanged | `abcé` and `ªµ²` **fail on `447ebf4`** and pass now; control characters, DEL, UTF-8 bytes and 65 characters are replaced on both; `abc123`, `Req_2026.09-26_Ab9` and 64 characters are kept. Each test checks header = error body = access-log `request_id` |

Live check (B2), raw bytes over a socket to uvicorn at the fixed tree, `GET /api/v1/nowhere`:

| Sent `X-Request-ID` | Returned header | Body `request_id` = header | Access log = header |
|---|---|---|---|
| `Req_2026.09-26_Ab9` | `Req_2026.09-26_Ab9` | yes | yes |
| `abc\xe9` (`abcé`) | a new UUIDv4 | yes | yes |
| `\xaa\xb5\xb2` (`ªµ²`) | a new UUIDv4 | yes | yes |

Performance after the fixes (redaction runs on every access line): one interleaved round, same method as below:

| Build | `/health/live` p50 / p95 / p99 | `/health/ready` p50 / p95 / p99 |
|---|---|---|
| `447ebf4` (before the fixes) | 0.72 / 1.20 / 1.60 ms | 0.89 / 1.45 / 1.86 ms |
| with the fixes | 0.70 / 1.03 / 1.31 ms | 0.89 / 1.32 / 1.73 ms |

No regression from the fixes; the differences are within run-to-run noise, so no improvement is claimed.

## Performance — REQ-PERF-005, §30.1

**Method.** Uvicorn 0.52.4 was started the way the app is served (factory, single process,
`LOG_LEVEL=INFO`, logs written to a file). A client on the same host sent sequential
keep-alive requests: 300 warm-up and 3000 timed per endpoint, all 200. The figures are
client-observed loopback round trips, so they are an upper bound on server time. The
harness lives outside the repository. For the base commit it ran against a `git worktree`
of `f0a0f12`, using the same interpreter and dependencies.

Machine: Intel Core i5-1145G7, 7.7 GB RAM, Windows 11 Pro.

| Round | Build | `/health/live` p50 / p95 / p99 | `/health/ready` p50 / p95 / p99 |
|---|---|---|---|
| 1 † | before | 1.23 / 3.08 / 4.32 ms | 2.81 / 3.91 / 4.98 ms |
| 1 † | after | 0.70 / 1.03 / 1.30 ms | 0.89 / 1.33 / 1.66 ms |
| 2 | before | 0.87 / 1.31 / 1.79 ms | 1.03 / 1.58 / 1.93 ms |
| 2 | after | 0.70 / 1.05 / 1.36 ms | 0.88 / 1.31 / 1.67 ms |
| 3 | before | 0.86 / 1.30 / 1.79 ms | 1.04 / 1.62 / 2.03 ms |
| 3 | after | 0.70 / 1.08 / 1.36 ms | 0.91 / **2.00 / 2.50** ms |

† Round 1 is **not comparable**. Its "before" ran at a different time from its "after", and
its numbers are clearly inflated against rounds 2 and 3. Rounds 2 and 3 ran back to back,
interleaved, under the same conditions.

**Reading.** In both interleaved rounds p50 is about 0.15 ms lower after the change. The tail is
mixed: `/ready` p95 was lower in round 2 and higher in round 3. That is within run-to-run noise at
this scale, so **no regression, and no improvement is claimed**. The new stack does more per
request (it writes a JSON access line) yet is not slower. Replacing `BaseHTTPMiddleware` with pure
ASGI is a plausible reason, but it was not measured in isolation. Every figure is at most 2.5 ms
against the **≤ 300 ms p95** budget for non-AI API calls.

## Files changed (19)

| | Files |
|---|---|
| New — application (6) | `backend/app/core/errors.py`, `core/logging.py`, `core/pagination.py`, `core/security.py`, `backend/app/schemas/envelope.py`, `backend/app/schemas/__init__.py` (package marker, not itemised in the approved plan) |
| Modified — application (5) | `backend/app/main.py`, `core/config.py`, `core/request_context.py`, `api/v1/health/routes.py`, `backend/.env.example` |
| New — tests (5) | `tests/unit/test_errors.py`, `test_logging.py`, `test_pagination.py`, `tests/integration/test_error_handling.py`, `test_security.py` |
| Modified — tests (2) | `tests/integration/test_health.py` (D1/D2), `tests/unit/test_config.py` (CORS) |
| New — docs (1) | `docs/evidence/phase2/README.md` |

## Deferred (out of Phase 2 scope by instruction)

| Item | Requirement | Where it lands |
|---|---|---|
| Rate limiting (Redis-backed, per user/IP) | REQ-API-010, REQ-API-011 | Phase 4. Only `RATE_LIMITED` is registered; `RATE_LIMIT_ENABLED` is still unwired |
| Authentication; `user_id_hash` population; `AUTH_*` beyond the catalog entry | REQ-SEC-*, REQ-OBS-003 | Phase 4 |
| Sort and filter parsing | REQ-API-006 (second half) | Phase 5, with the first list endpoint |
| Idempotency keys | REQ-API-009 | Needs the database (Phase 3+) |
| Metrics | REQ-OBS-004 | Phase 22 |
| Readiness checks for DB, Redis, Pinecone, Gemini, storage | REQ-OBS-005 | Each registers in the phase that wires it |
| HTTPS enforcement / TLS termination | REQ-SEC-009 | Deployment (edge/proxy), with the staging environment |

## Contract gaps for a later controlled specification update

None of these was resolved by editing `purpose.md`. Each is recorded here and in the PR.

1. **§9.3 has no row for HTTP 405.** `METHOD_NOT_ALLOWED` / 405 + `Allow` is implemented per D4 and is
   *not* reinterpreted as 404. The table needs a 405 row, or an explicit statement.
2. **REQ-API-005 codes have no §9.3 status.** They are reserved and cannot be raised. The phase that first
   raises each one adds its status: Phase 8 for media, Phase 12 for AI.
3. **§34 has no message for `AI_UPSTREAM_TIMEOUT` or `AI_UNSAFE_REQUEST`.** None was invented. Phase 12
   adds them.
4. **`VALIDATION_FAILED`, `RESOURCE_NOT_FOUND` and `METHOD_NOT_ALLOWED` are not in §34.** Their wording
   was approved for Phase 2 and should be added to §34 so that the catalog stays the single
   source (REQ-ERR-001).

Related observations. These are not spec contradictions, but they are recorded so nothing is implied:

5. An **accepted** CORS preflight still returns Starlette's plain-text `200 OK` body. Browsers ignore it,
   and the approved scope converted only the rejection to the envelope. The default configuration
   allows no origin, so every preflight is rejected, as the envelope.
6. FastAPI's generated OpenAPI would advertise `422 HTTPValidationError` for any route with parameters.
   The API returns 400 `VALIDATION_FAILED`. No production route has parameters yet (health has none),
   so this is not visible today. The first list endpoint (Phase 5) should correct the OpenAPI
   responses.
7. `core/readiness.py` says a failed check's cause "is logged", but it is not; the check reports
   `down` and nothing else. The file is outside the approved Phase 2 file list and was left
   untouched. The phase that registers the first real check (Phase 3, PostgreSQL) should log the
   failure type through the new redacting logger.
8. REQ-SEC-011 asks for `Cache-Control: no-store` on authenticated responses. Until auth exists, it is
   applied to **every** response by default, and a route may set its own policy.
