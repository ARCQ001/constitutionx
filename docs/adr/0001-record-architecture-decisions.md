# ADR 0001 — Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-09-09
- **Phase:** 0
- **Requirements:** REQ-DOC-005, REQ-DOC-006, REQ-AGT-002

## Context

`docs/purpose.md` is normative and freezes the architecture, the module registry
and the technology choices. It does not, and should not, record every local
decision taken while implementing it — for example which exact package version
was pinned, or how a requirement that spans two phases was sequenced.

Those decisions still need a written home. Without one they survive only in a
commit message or in an agent's context, and the next contributor re-derives them
or, worse, silently contradicts them.

## Decision

Architecture decisions are recorded as numbered Markdown files in `docs/adr/`,
named `NNNN-short-slug.md`, using the sections in this record.

An ADR is written when a decision:

- resolves an ambiguity in the specification without changing it,
- sequences a requirement across phases,
- pins a version or selects a tool the specification leaves open (REQ-DOC-006), or
- would otherwise be invisible in the code.

An ADR **cannot** change a MUST. Changing a MUST requires a version bump and a
change-log line in `docs/purpose.md` itself (REQ-DOC-005). If implementation and
specification diverge, they are reconciled in the same pull request.

ADRs are append-only. A decision that no longer holds is superseded by a new ADR
that references it; the original is marked `Superseded by ADR NNNN` and kept.

## Consequences

- Every non-obvious choice has one discoverable home.
- The specification stays the specification, rather than accumulating
  implementation detail.
- Reviewers can tell an interpretation apart from an invention, which is what
  REQ-DOC-006 and REQ-AGT-002 are protecting.
