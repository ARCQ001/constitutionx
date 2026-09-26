# ADR 0005 — Two design-system components are deferred to their own phases

- **Status:** Accepted
- **Date:** 2026-09-10
- **Phase:** 1
- **Requirements:** REQ-DS-003, REQ-DS-004, REQ-DS-006, REQ-PHZ-001, REQ-AGT-003

## Context

Section 28 heads its table **"Mandatory reusable components (REQ-DS-003)"** and
lists nineteen. Section 42's Phase 1 exit gate reads "Tokens + **all components
exist**; gallery route; one screen with all four states + tests".

Two of the nineteen have no subject at Phase 1, and cannot be designed honestly
without one:

| Component | Blocked on | Arrives |
|---|---|---|
| `AppVideoPlayer` | The HLS player package, which section 8.1 deliberately leaves unnamed: "Verify current maintenance status before pinning (§0.6)". Its chrome is also shaped by REQ-VID-012 (resume prompt), REQ-VID-017 (captions, speed, fullscreen) and REQ-VID-039 (one active controller). | Phase 8 |
| `AppDiagramCanvas` | The `visual_module` / `visual_node` / `visual_edge` schema (§10.3) and the REQ-VIS-006 render budget of one second for sixty nodes. | Phase 7 |

Building them now means pinning a package roughly seven phases before first use
— fixing the maintenance check §0.6 asks for at a stale moment — and guessing a
data contract that section 10.3 has not yet been implemented against.

The alternative considered was shipping hollow shells. Rejected: a widget with
no behaviour is placeholder code in a production path (§41.5), it carries no
meaningful assertions, and it would inflate the Phase 1 coverage figure with
widgets nothing exercises.

A third component, `AppCitationList`, was initially grouped with these two and
then separated. Nothing blocks it: its contract is the Citation object in
section 16.1, complete today, and it has no package dependency. It is built in
Phase 1.

## Decision

Seventeen of the nineteen components ship in Phase 1, including
`AppCitationList`. `AppVideoPlayer` and `AppDiagramCanvas` are deferred to the
phases that create their subjects — Phase 8 and Phase 7 respectively.

**No hollow placeholder implementation is created for either.** They do not
exist until they can be built properly, which is the point of deferring rather
than stubbing.

The Phase 1 exit gate is therefore met in substance but not in the literal
wording of "all components exist". That gap is recorded here rather than
papered over, on the precedent of ADR 0002.

## Consequences

- The component gallery (REQ-DS-006) shows seventeen components. It gains the
  remaining two as their phases land.
- REQ-DS-004 still binds: when Phase 7 or 8 needs that UI, the component is
  **added to the design system**, never styled inline in a feature. The CI
  boundary check for raw Material widgets in `mobile/lib/features` already
  enforces the general form of this.
- No frozen technology choice was made or pre-empted. In particular the HLS
  player is still unpinned, which is the state section 8.1 wants until Phase 8.

## Closing this out

Phase 7 adds `AppDiagramCanvas`; Phase 8 adds `AppVideoPlayer` together with the
pinned player package. When both exist, update this record to Superseded and the
nineteen are complete.
