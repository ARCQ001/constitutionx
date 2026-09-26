# ConstitutionX

Makes the Constitution of India understandable, visual, searchable, conversational,
applicable, practisable and measurable.

> **[`docs/purpose.md`](docs/purpose.md) (CX-SPEC v3.1) is the normative specification.**
> It binds every contributor and every AI coding agent working in this repository.
> Where this README and the specification disagree, the specification wins.

Educational tool. Not a legal service, and not a source of legal advice.

---

## Status

Phases are defined with their exit gates in section 42 of the specification.

| Phase | Status |
|---|---|
| 0 — repository, layout, CI skeleton, environment separation | Conditionally closed: REQ-GIT-004 branch protection not platform-enforced ([ADR 0004](docs/adr/0004-branch-protection-platform-constraint.md)) |
| 1 — Flutter architecture and design system | **Closed 2026-09-26 with approved governance exceptions** — see the [Phase 1 closure record](docs/evidence/phase1/README.md#phase-1-closure) |
| 2 — FastAPI foundation | Not started |

Closure with exceptions is a project-owner decision recorded in ADRs; it does not
change `docs/purpose.md` and does not turn any exception into a PASS.

## Layout

The structure below is fixed by REQ-ARCH-001 and must not drift.

```
.github/workflows/ci.yml    quality gates (section 38)
docs/purpose.md             the specification
docs/adr/                   architecture decision records
docs/video-scripts/         approved video scripts (REQ-VPR-006)
backend/                    FastAPI. api -> service -> repository -> adapter
  app/api/v1/<module>/      thin routes: validate, delegate, map errors
  app/services/             business logic
  app/repositories/         database access only
  app/domain/               entities, Rule Engine, XP table, scoring rubric
  app/ai/                   the ONLY place Gemini and Pinecone are reached
  app/media/                object storage adapter and signed URLs
  app/db/                   models and migrations
  app/workers/              background jobs
  data/                     source documents and processed chunks
  scripts/                  ingestion, embedding, media, verification
  tests/                    unit, integration, eval
mobile/                     Flutter. the only frontend
  lib/core/                 config, network, security, routing, theme, cache
  lib/features/<feature>/   each with data, domain, application, presentation
  lib/shared/               design-system components, widgets, models
  test/                     unit, widget, integration
```

## Requirements

| Tool | Version used |
|---|---|
| Python | 3.12 |
| Flutter | 3.41.6 (stable) |
| Dart | 3.11.4 |

## Backend

```bash
cd backend
python -m venv .venv && . .venv/Scripts/activate   # Windows
pip install -e ".[dev]"

cp .env.example .env        # then fill in the values; never commit .env
uvicorn app.main:create_app --factory --reload
```

Health probes: `GET /api/v1/health/live` and `GET /api/v1/health/ready`.

```bash
ruff format --check .        # stage 1
ruff check .                 # stage 2
mypy                         # stage 3
pytest --cov=app             # stages 6 and 7
```

## Mobile

Configuration is supplied at build time and contains no secrets (REQ-FE-008).

```bash
cd mobile
flutter pub get
dart run build_runner build          # Freezed output; not committed
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000 --dart-define=APP_ENV=development

dart format --set-exit-if-changed $(git ls-files '*.dart')
flutter analyze --fatal-infos --fatal-warnings
flutter test --coverage
```

Generated `*.freezed.dart` files are git-ignored and rebuilt by `build_runner`,
so run it after a clean checkout or a model change.

## Design system

All colour, type, spacing, radius, elevation, motion and opacity values live in
`mobile/lib/core/theme/`; the components that consume them live in
`mobile/lib/shared/components/`. Feature code composes those components and
never sets a raw style value (REQ-FE-012), and never uses a raw Material
`ElevatedButton`, `TextField`, `Card`, `Chip`, `AlertDialog`, `BottomSheet` or
`SnackBar` (REQ-DS-005, enforced in CI).

A debug-only gallery at `/_gallery` shows every component in every state, for
the visual review at each phase gate (REQ-DS-006). It is not registered in
release builds.

Contrast is verified rather than eyeballed: `test/unit/core/theme/contrast_test.dart`
computes the WCAG ratio for every colour pair in both themes against the
REQ-A11Y-002 floors.

Two components in the section 28 table are deferred to the phases that create
their subjects — `AppDiagramCanvas` (Phase 7) and `AppVideoPlayer` (Phase 8).
See [ADR 0005](docs/adr/0005-design-system-component-sequencing.md).

## Quality gates

CI runs the section 38 stages on every push to `main`, `develop` and `feature/**`,
and on every pull request. A red pipeline blocks merge. Tests are never skipped,
weakened or suppressed to go green (REQ-CI-002, REQ-AGT-012).

| Area | Coverage floor |
|---|---|
| `backend/app/domain/` | 90% |
| Backend overall | 80% |
| Flutter `domain/` + `application/` | 80% |
| Flutter overall | 70% |

## Branching

```
main       production-ready, always green
develop    integration branch for completed phases
feature/*  feature/<phase>-<slug>
fix/*  chore/*
```

Never commit directly to `main`. Commits use Conventional Commits with the module
slug as the scope, and the body lists the requirement IDs implemented (REQ-GIT-008).

### These rules are not enforced by GitHub

REQ-GIT-004 requires `main` and `develop` to be protected — pull request required,
CI green before merge, no force-push, no history rewrite. **That protection is not
active.** GitHub refuses it for a private repository on a personal account under
the current plan:

```
403 Upgrade to GitHub Pro or make this repository public to enable this feature.
```

So the rules above are **process controls, honoured by contributors, not
guarantees enforced by the platform**. A direct push or a force-push to `main`
would currently succeed. Treat the discipline as load-bearing.

The constraint, the substitute controls and the three ways to resolve it are
recorded in [ADR 0004](docs/adr/0004-branch-protection-platform-constraint.md).
REQ-GIT-004 is tracked as unsatisfied; it has not been waived or rewritten.

## Secrets

Nothing in this list may ever be committed, in any form, at any time
(REQ-SEC-015, REQ-GIT-015): `.env` files, API keys, Gemini or Pinecone
credentials, the JWT secret, database passwords, object-storage credentials,
signing keystores, private certificates.

If a secret does reach the remote: **stop, rotate the secret, then clean history,
then report** (REQ-SEC-018). Deleting the file in a later commit is not a fix.

Media binaries are never committed either. Video lives in object storage behind a
CDN, never in git and never in PostgreSQL (REQ-VID-002, REQ-GIT-016).
