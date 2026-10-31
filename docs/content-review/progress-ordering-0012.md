# Video progress ordering — proposed migration 0012 (for owner review)

Written 2026-10-19. **Not applied to `constitutionx_demo`.** Tested only on the guarded test
database. Code is in place behind `VIDEO_PROGRESS_SESSIONS` (default off), so the demo database at
0011 keeps working unchanged.

## Problem
Today's ordering uses the client's `sent_at` (server-bounded, server-corrected in the app). That
is not a server guarantee: a report clamped to its arrival time could still apply, and a client
clock is never proof of order.

## Design (server-verifiable)
1. `POST /videos/{id}/playback` returns `playback_session`: an HMAC-signed token (key derived
   from `JWT_SECRET` for this purpose only) naming the user, the video, a random session id and the
   **server** time the session started (µs). It lives 24 hours.
2. Each `PUT /videos/{id}/progress` carries the token and `seq` (1, 2, 3 … within the session).
3. The server verifies the signature, user and video, then applies the report only if
   `(session issued at, seq)` is greater than the pair stored on the row; it stores the new pair
   and sets `last_watched_at` to **server** time. Watched time is capped by server time between
   applied reports.

| Case | Result |
|---|---|
| Retry of a report (same seq) | No change |
| Replay after any Redis/cache expiry | No change (ordering is in PostgreSQL) |
| Older report arriving after a newer one | No change |
| App restart / new playback | New session issued later by the server → its reports win; in-flight reports of the old session no longer apply |
| Two devices / parallel sessions | The later-issued session wins |
| Backward seek | The next seq in the session → position moves back; `max_position_seconds` never decreases |
| Forged / other user's / other video's / expired token | 400, nothing applied |

## Exact schema change
```sql
ALTER TABLE video_progress ADD COLUMN last_session_at TIMESTAMPTZ NULL;
ALTER TABLE video_progress ADD COLUMN last_report_seq INTEGER NULL;
```
File: `backend/app/db/migrations/versions/0012_video_progress_session.py`. No existing value
changes; existing rows get NULL and their next report applies.

**Rollback (downgrade):** drops the two columns. Only ordering metadata is lost — no position,
watched time, completion or other data. Set `VIDEO_PROGRESS_SESSIONS=false` first; the app then
uses the timestamp ordering again.

## Protected contract text to change (§10.4 and §20.1)
- §10.4 `video_progress(...)`: add `last_session_at TIMESTAMPTZ NULL, last_report_seq INT NULL`.
- REQ-VID-014: "Progress updates are ordered by a server-signed playback session and a per-session
  sequence; a report not newer than the last applied one changes nothing. `max_position_seconds`
  never moves backwards."

## How it would be applied (after approval)
Same procedure as 0010/0011: confirm target and revision 0011, private backup with checksum and
a restore test into the disposable database, fingerprints, `alembic upgrade 0012`, verify, then
switch `VIDEO_PROGRESS_SESSIONS=true` and rebuild the app (which already sends token and seq).

## Evidence so far
Test database only: the migration cycle (upgrade/downgrade through 0012) and schema contract pass
(508 database tests); `test_session_ordering_is_server_verifiable` covers retry, late replay with a
fresh client timestamp, backward seek, a new session superseding an old one, an in-flight old-
session report, and forged/missing tokens. App: unit test for token + increasing seq.
