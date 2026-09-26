# ADR 0009 — The literal TalkBack walkthrough is an accepted limitation for Phase 1

- **Status:** Accepted
- **Date:** 2026-09-26
- **Phase:** 1
- **Decision owner:** project owner, at the Phase 1 gate review
- **Requirements:** REQ-A11Y-008 (verification method), REQ-A11Y-003, REQ-A11Y-004,
  REQ-A11Y-005, §29 ("the rest is verified at each phase gate"), §40
  ("Accessibility criteria (§29) verified for new UI")

## Context

REQ-A11Y-008 requires "logical screen-reader traversal on every screen". The
specification does not name a particular screen reader or verification method.
For Phase 1 the plan was to verify it twice: by inspecting the Flutter
semantics tree, and by a literal TalkBack walkthrough on the physical device.

The verification device is a Xiaomi POCO M4 Pro, Android 13 (API 33), MIUI.
On it the walkthrough cannot be executed from the workstation:

- adb input injection is refused — `SecurityException: Injecting input events
  requires ... the INJECT_EVENTS permission` (checked on 2026-09-10, -17 and -25);
- TalkBack is installed but cannot be enabled from adb — MIUI refuses
  `WRITE_SECURE_SETTINGS`.

The project owner took on a manual walkthrough on 2026-09-26, then decided to
skip it for Phase 1.

## Decision

The literal TalkBack walkthrough is recorded as:

> **ACCEPTED LIMITATION — not executable on this device due to MIUI/device
> restrictions.**

- **This is NOT a PASS.** No TalkBack result is claimed, and none has been
  produced. Nothing in the evidence may be read as a TalkBack observation.
- The specification is unchanged. REQ-A11Y-008 is not waived and not
  reinterpreted; only this verification step is recorded as not performed.

## Evidence retained

The accessibility evidence gathered by other means remains valid and is kept:

| Evidence | What it shows | Where |
|---|---|---|
| Semantics tree, shipped binary | Every node labelled; logical order "Articles" → "No Articles yet" → explanation → "Check again"; "Check again" exposed as a `Button`; only this app's nodes | `docs/evidence/phase1/shipped-binary/ui-tree.xml` |
| Semantics tree, debug build | The same, plus "Open component gallery" exposed as a `Button` | `docs/evidence/phase1/debug-build/ui-tree-debug.xml` |
| Touch targets | "Check again" bounds `[58,1444][1022,1559]` = 115 px tall at the device's effective scale of 2.4 (display-size override 384 dpi) = 48 dp; widget tests assert ≥ 48 dp on every interactive component | same tree; `mobile/test/widget/**` |
| Semantics tests | Button role with enabled state for loading and disabled buttons; loading label "Save, loading"; icon-button label; gallery entry label "Open component gallery"; progress value "62%"; an Article row read as one sentence. Heading semantics and badge labels are implemented but **not** asserted by a test | `mobile/test/widget/**` |
| Text scaling | Widget tests at exactly 2.0× with no overflow; on device, enlarged system text (≈ 2.1× measured from line pitch; the exact setting value was not recorded) rendered without clipping | tests; `shipped-binary/03-empty-large-text-approx-2x.png` |

What this evidence does **not** establish: how TalkBack itself — its gestures,
focus movement, announcements and MIUI's accessibility layer — behaves with the
app. That is the residual risk this decision accepts.

## Later validation

A literal TalkBack walkthrough can be performed on a compatible device — one
where TalkBack can be enabled and driven, or where a person runs it by hand —
before or when broader accessibility validation requires it, and at the latest
for the §43.1 production-readiness audit ("Accessibility pass completed"). Its
result replaces this limitation, and this record is then marked Superseded.

## Governance note

The specification has no waiver mechanism. §0.1 makes MUST absolute, §40 says a
feature short of every item is "in progress", and §0.5 allows changing a MUST
only by a version bump. This record therefore documents a project-owner
decision about a verification method; it does not change the Definition of
Done.
