# ADR 0004 — REQ-GIT-004 branch protection is blocked by the GitHub plan

- **Status:** Accepted
- **Date:** 2026-09-10
- **Phase:** 0
- **Requirements:** REQ-GIT-004 (unsatisfied), REQ-GIT-003, REQ-GIT-006, REQ-GIT-012, REQ-GIT-013, REQ-CI-002

## Context

REQ-GIT-004 is normative and unambiguous:

> `main` and `develop` are protected: PR required, CI must pass, force-push and
> history rewrite forbidden.

The repository is `ARCQ001/constitutionx` — a **private** repository owned by a
**personal** account (`owner_type=User`, no organization). On the account's
current GitHub plan, both mechanisms that could implement REQ-GIT-004 are refused
by the platform with the same error:

```
GET repos/ARCQ001/constitutionx/branches/main/protection
GET repos/ARCQ001/constitutionx/rulesets

403 {"message": "Upgrade to GitHub Pro or make this repository public
                 to enable this feature."}
```

This is a plan entitlement, not a permission or token problem. The token carries
`repo` and `workflow` scopes and can push to both branches; GitHub is declining
the feature itself. GitHub's documentation matches: protected branches are
available on public repositories under Free, and on public **and private**
repositories under Pro, Team and Enterprise.

Two remedies would work and both were explicitly rejected by the project owner:
purchasing GitHub Pro, and making the repository public. Making it public is a
disclosure decision about the whole codebase, not a CI convenience.

## Decision

REQ-GIT-004 is recorded as **unsatisfied, blocked by a platform constraint**. It
is not implemented, not waived, and not rewritten.

The requirement text in `docs/purpose.md` is left exactly as it stands. A
requirement that cannot currently be enforced is tracked as an open gap; editing
the specification so the gate appears green would defeat the purpose of having
the gate (REQ-CI-002, REQ-AGT-012).

Until the plan changes, the guarantees REQ-GIT-004 asks for are maintained as
**process controls**. They are honoured by contributors and agents, and they are
**not enforced by GitHub**:

| REQ-GIT-004 guarantee | Platform-enforced? | Substitute control |
|---|---|---|
| No direct commits to `main` | **No** | REQ-GIT-003; `main` only ever advanced by a gate merge from a green `develop` (REQ-GIT-006) |
| PR required | **No** | Project process; changes land on `feature/*`, `fix/*`, `chore/*` and merge via PR |
| CI must pass before merge | **No** (advisory) | CI runs on every push to `main`, `develop` and `feature/**`; a red branch is fixed before new work (REQ-GIT-011) |
| No force-push | **No** | REQ-GIT-012; never `--force`, never amend a pushed commit, never `reset --hard` a pushed branch |
| No history rewrite | **No** | REQ-GIT-012 |

The distinction matters and must not be blurred: nothing mechanically prevents a
direct or forced push to `main` today. The protection is procedural.

## Consequences

- Phase 0 closes **conditionally**. Every implementable gate in section 42 passes;
  REQ-GIT-004 alone remains open, for a reason outside the codebase.
- The gap is real, not cosmetic. A mistaken `git push --force origin main` would
  succeed. Contributors carry a duty the platform would otherwise carry.
- This ADR is the single place the gap is recorded. Any claim elsewhere that
  branch protection is "enabled" is false and must be corrected.

## Reopening this decision

REQ-GIT-004 becomes satisfiable, with no code change, by any one of:

1. **GitHub Pro** on `ARCQ001` — keeps the repository private; the cheapest
   compliant path.
2. **Making the repository public** — free, but a disclosure decision.
3. **Transferring to an organization on GitHub Team** — private and protected,
   costs more than Pro.

An organization on GitHub **Free** does *not* resolve it; private repositories
there remain unprotected.

When one is chosen, configure on both `main` and `develop`: require a pull
request, require the CI status check to pass, and block force-pushes and
deletions. Then update this ADR's status to Superseded, correct `README.md`, and
close the gap in the Phase 0 record.
