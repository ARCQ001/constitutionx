# ADR 0006 — The Phase 1 Articles repository, and where Phase 5 replaces it

- **Status:** Accepted
- **Date:** 2026-09-10
- **Phase:** 1
- **Requirements:** REQ-FE-001, REQ-FE-003, REQ-FE-004, REQ-AGT-003, REQ-API-012

## Context

Section 42's Phase 1 exit gate requires "one screen with all four states +
tests". REQ-FE-003 fixes those states as a Freezed union
(`Initial | Loading | Success(data) | Empty | Error(message, retryable)`) and
REQ-FE-004 requires each to be visually implemented and covered by a widget test.

A screen needs a data source, and there is none: the Articles API arrives in
Phase 5 (§42), behind the FastAPI foundation in Phase 2 and auth in Phase 4.

The obvious shortcut — returning a handful of invented Articles so the screen
looks populated — is doubly forbidden. REQ-AGT-003: never invent Article
numbers. Section 41.5: no placeholder data left in a production path. It would
also put fabricated constitutional text in front of a user, which is the exact
failure the whole citation apparatus exists to prevent.

Deferring the screen to Phase 5 was considered and rejected: the design system
would ship with no consumer, and REQ-FE-003 and REQ-FE-004 would go unproven
until Phase 5. The gallery is not a substitute — it is static and debug-only
(REQ-DS-006), and exercises no async state at all.

## Decision

`ArticleRepository` is defined in Phase 1 as a **domain-level interface**. It is
not a new abstraction invented for convenience: `Repository` is a named layer of
the chain REQ-FE-001 mandates, `Widget -> Notifier -> UseCase -> Repository ->
RemoteDataSource -> API`.

Two constraints make it safe:

1. **It returns empty, and fabricates nothing.**
   `EmptyArticleRepository.fetchArticles` returns `const []`. The screen renders
   its genuine empty state, which is an honest thing for the app to show while
   no content source exists. Loading is a real async gap; Error and Success are
   exercised by injected implementations in tests, never in the app.

2. **It is typed in domain entities, never a guessed DTO.**
   `ArticleSummary` comes from the `article` row in section 10.2, projected per
   REQ-API-008 (list responses omit heavy fields like `official_text`). No
   request shape, no response envelope and no JSON is assumed. Section 9.7 lists
   `GET /articles`, but its contract is settled in Phase 5 — encoding a guess
   now would bake an unverified API into the domain layer, which is the precise
   debt this decision is meant to avoid.

## The swap point

Phase 5 changes **one provider**:

```dart
// mobile/lib/features/articles/application/articles_controller.dart
final articleRepositoryProvider = Provider<ArticleRepository>(
  (ref) => const EmptyArticleRepository(),   // Phase 1
);
```

It becomes the remote implementation, which maps the section 9.2 envelope onto
`ArticleSummary`. The interface, the use case, the notifier, the state union,
the screen and every widget test survive unchanged — that is the whole migration.

**`mobile/lib/features/articles/data/empty_article_repository.dart` MUST be
deleted in the same change.** Leaving it behind would be dead production code,
and a binding that can silently fall back to "no Articles" is worse than no
binding at all. The file header carries this instruction, and a Phase 1 test
asserts the provider currently resolves to it, so the swap is visible when it
happens.

## Consequences

- The Articles screen ships in Phase 1 showing its empty state. This is not a
  defect and must not be "fixed" with sample content.
- No fabricated constitutional content exists anywhere in the app.
- Phase 1 proves the REQ-FE-001 layering and the REQ-FE-003 union end to end,
  which is what the exit gate is for.
- Phase 5 inherits a real contract to satisfy rather than a screen to invent.
