# ADR 0008 — The screen-transition budget is verified when a real navigation path exists

- **Status:** Superseded by ADR 0012
- **Date:** 2026-09-26
- **Phase:** 1 (verification deferred)
- **Requirements:** REQ-PERF-005 (§30.1 "Screen transition to first content ≤ 400 ms
  (skeleton immediately)"), REQ-UIX-008, REQ-OBS-013

## Context

Section 30.1 sets a budget for moving between screens: first content — a
skeleton at minimum — within 400 ms of the transition. REQ-PERF-005 requires
each phase gate to measure the paths it touched.

The Phase 1 app has no path to measure. Articles is the start route, so it is
reached by launching the app, not by navigating to it. The only in-app
navigation is the push into the component gallery, which exists in debug
builds only (REQ-DS-006, REQ-ENV-003); debug timings are not representative and
are not valid evidence for §30.1.

Two substitutes were available and both are rejected:

| Substitute | Why it is rejected |
|---|---|
| Add a route or button that navigates into Articles, then time it | It measures navigation the product does not have. Building a path solely to produce a passing number is manufactured evidence. |
| Report launch-to-first-frame (≈ 400 ms) as the transition | It is a different metric — process start and engine initialisation dominate it — and a figure that happens to sit near 400 ms would be misread as a result. |

## Decision

The screen-transition budget is **not measurable in Phase 1** and is **not
claimed**. Its verification is **deferred**, not waived: the budget and
REQ-PERF-005 are unchanged.

What Phase 1 does establish is the precondition the budget depends on: the
Articles screen renders a layout-matched skeleton the moment it builds
(REQ-UIX-008, covered by widget tests and device captures), and the Loading
state is distinct from Initial, so a future transition has something to show
immediately.

## When it is measured

At the first phase gate that ships a real in-app navigation into a content
screen. On the current plan that is expected to be Phase 4 (sign-in redirecting
to the first screen) or Phase 5 (Articles list to Article detail), whichever
lands first.

That phase gate must, on a physical mid-range device in a profile build:

1. measure route push to first content frame for the new path, several runs;
2. confirm a skeleton appears in the first frame after the transition;
3. record the numbers in the phase's evidence against the ≤ 400 ms budget;
4. update this record to Superseded.

The Phase 1 performance baseline (`docs/evidence/phase1/README.md`) records
this item as deferred so the comparison REQ-OBS-013 asks for starts at that gate.
