# ADR 0007 — The non-retryable error state has no next action until Phase 4

- **Status:** Superseded by ADR 0011
- **Date:** 2026-09-25
- **Phase:** 1 (deferring to Phase 4)
- **Requirements:** REQ-UIX-010 (unsatisfied for this state), REQ-ERR-003
  (unsatisfied for this state), REQ-FE-006, REQ-FE-009, REQ-UIX-006, REQ-AGT-003

## Context

On-device capture `docs/evidence/phase1/instrumented-fixture/states/error-nonretryable-light.png`
shows the Articles screen for a failure that cannot be retried: an icon, a
heading and the section 34 message, and **no action at all**.

Two binding rules are unmet for that state:

- REQ-UIX-010: "Every error state has a human message (§34), **a retry or
  alternative action**, and never a raw error code as the headline."
- REQ-ERR-003: "Every error state offers a next action."

`AppErrorState` already anticipated this: its `onRetry` doc says the screen
"supplies" the alternative itself. `ArticlesScreen` does not.

## Why Phase 1 cannot honestly satisfy it

Only two codes are non-retryable: `notFound` and `authSessionExpired`.

A list endpoint does not return 404 (section 9.3 reserves `*_NOT_FOUND` for a
missing resource), so on the Articles list the reachable non-retryable case is
an expired session — which cannot occur before authentication exists in Phase 4.
Nothing in `lib/` throws `AppError` today (`EmptyArticleRepository` is the only
implementation and it always returns an empty list), so the state is
unreachable in the shipped Phase 1 binary.

Every candidate Phase 1 action is dishonest or dead:

| Candidate | Why it is rejected |
|---|---|
| "Try again" | Retrying cannot succeed for an expired session. It would promise recovery that will not happen. |
| A disabled "Sign in" button | A control that does nothing. REQ-UIX-006: "Nothing feels dead." |
| "Go back" | Articles is the root route in Phase 1. There is nowhere to go. |
| A real sign-in destination | That is the Phase 4 authentication flow. Building it here would invent an unspecified auth implementation. |

## Decision

The next action for the non-retryable error state is **deferred to Phase 4**.
Neither REQ-UIX-010 nor REQ-ERR-003 is waived or reinterpreted, and the
specification is unchanged; the gap is recorded here as unmet and tracked.

### Intended Phase 4 behaviour

Per REQ-FE-006, a failed refresh clears credentials and moves the app to the
unauthenticated state; per REQ-FE-009 the single GoRouter redirect guard then
sends the user to sign-in. The error state additionally offers an explicit
**"Sign in"** action, so the next step is available whether the user arrives by
redirect or is already looking at the screen.

### Phase 5

`notFound` becomes reachable when detail screens arrive (`/articles/{id}`).
Phase 5 defines its action — expected to be a return to the list it came from —
and must not inherit this deferral by default.

### Phase 4 exit condition

Phase 4 does not pass its gate until:

1. the non-retryable error state on every screen offers a real next action;
2. `mobile/test/widget/articles_screen_test.dart` replaces the placeholder test
   named below with one that **requires** an action to be present;
3. this record is updated to Superseded.

## The Phase 1 test

The original test asserted only that the retry button was absent, which quietly
encoded the gap as correct behaviour. It is renamed and re-scoped to state the
deferral, and it fails as soon as any action appears — so Phase 4 cannot add a
"Sign in" button without being forced to update the assertion.

```
non-retryable error has no next action yet — DEFERRED to Phase 4 (ADR 0007)
```

The test is not skipped and not marked xfail (REQ-CI-002, REQ-AGT-012); it
passes today by describing exactly what ships, and it is the tripwire for the
Phase 4 change.
