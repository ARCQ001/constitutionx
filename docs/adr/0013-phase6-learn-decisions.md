# ADR 0013 — Phase 6 Learn decisions (first slice)

- **Status:** Accepted (owner approval 2026-10-10, recorded in the section "Owner approval")
- **Date:** 2026-10-10
- **Phase:** 6 (Learn)
- **Decision owner:** project owner
- **Requirements:** REQ-PHZ-001 (Phase 6 gate), REQ-PHZ-002, REQ-MOD-001/005, REQ-API-006/007/008/010,
  REQ-CNT-001–009, REQ-REV-001–006, REQ-DB-005, REQ-PERF-002–005, REQ-FE-001/003/004/009/010,
  REQ-UIX-002/008/010, REQ-A11Y-003/004/005/008, REQ-ERR-003, REQ-SEC-011, REQ-AGT-003

This record keeps four things apart: **existing facts** (what the specification, schema, code and
committed data already say), **approved decisions** (the owner's, 2026-10-10), the **approved
proposals** P1–P6 and plans, and **deferred work and risks**.

## Existing facts

- **Specification.** `docs/purpose.md` v3.3, sha256
  `5d81fed016978f460a74a2d92369f62789396eee9b4c596da60c2469842fdca4`, is the baseline and is not
  modified by this slice. It defines Learn as module 3, "Teach me this topic in order", with no
  LLM (§4, §5). The Phase 6 exit is "Learn served from DB; progress marking works offline-tolerant"
  (§42). The first release targets "5–6 modules covering Fundamental Rights" (§52.3). §9 names
  `GET /learn/modules` and `GET /learn/modules/{id}`; the §9.8 content read contract covers only
  Articles, Cases, Institutions and Concepts, so no Learn response contract is specified.
- **Schema (Phase 3, migrated).** `learning_module(title, objective, body, topic, order_index,
  source_id, verification_status, reviewer_id, reviewed_at)`, plus `id`, `created_at` and
  `updated_at` as on every table. It has **no supersession columns** and **no `origin` column**, so
  AI-drafted module text could not be marked `ai_generated` (REQ-CNT-004). `content_relation` and
  `progress_item` also exist. No learning-module row or relation row exists in any committed data.
- **`content_relation`** (§10.2, `app/db/models/content.py`, migration `0002`): `from_type` and
  `to_type` are the `content_type` enum, which includes `learning_module` and `article`;
  `relation_type` is the enum `explains, related, cited_by, visualized_by, tested_by, applies_to`;
  the endpoints are polymorphic (no foreign key and no check constraint on type pairs or
  direction); one row per edge (`uq_content_relation_edge`); index on `(from_type, from_id)`.
  REQ-DB-005 makes it the only content-graph mechanism. No script, service, test or validator
  checks `content_relation` rows today; the only test inserts an Article → Article `related` edge
  to prove uniqueness. Neither the specification, ADR 0010 nor the code defines a direction for any
  relation type.
- **Omitted Articles.** The committed Part III records
  (`backend/data/processed/part_iii_articles.jsonl`) mark exactly three Articles `omitted`: **31,
  31D and 32A** (`EXPECTED_OMITTED` in `scripts/part_iii/articles.py`, enforced by
  `scripts/part_iii/artifact.py`). Like the other 27, they are `verified` and served in the
  development database, with titles ending "—Omitted.", so the Articles explorer never presents
  them as rights in force (ADR 0012, A4). Omission is recorded in the committed records, not in an
  `article` column.
- **Review rules.** §50.1: a **Content Reviewer** is "Project guide, or a designated team member
  with the source open", responsible for the factual correctness of derived content against the
  cited source. **REQ-REV-002:** author ≠ reviewer; "the person (or agent) who generated" an item
  must not be the one who marks it `verified`. REQ-REV-003 is the checklist; REQ-REV-005 requires a
  `reviewer_id` on everything served; REQ-REV-006 says to reduce volume rather than lower the bar.
  Precedent (ADR 0012, A5 and OA1): for verbatim Article text, the extraction author was the agent,
  and the owner, who generated none of the records, was the named Content Reviewer.
- **Existing content-read conventions** (`app/api/v1/articles/`, `app/core/pagination.py`,
  `app/core/errors.py`, `app/core/security.py`, `app/schemas/`):
  - bearer authentication runs first, so a request without a valid session is 401 whatever else is
    wrong with it;
  - the request is then validated, so a 400 never counts against the rate limit;
  - the §9.6 "Content reads" limit, 300 per minute per user, applies next, before the query, with
    `X-RateLimit-*` headers; over the limit is 429 `RATE_LIMITED`;
  - `Cache-Control: no-store` is the application-wide default (`app/core/security.py`), which
    content routes keep;
  - §9.4 pagination: `page` from 1, `page_size` 1–100, default 20; `meta` is
    `{page, page_size, total, has_next}`; any unknown or repeated parameter, or an out-of-range
    value, is 400 `VALIDATION_FAILED`, naming the location or parameter but never echoing the value;
    a malformed `{id}` is also 400;
  - the §9.2 envelopes: `{data, meta}` for a resource or a page, `{error: {code, message,
    request_id, details}}` for any failure; an unexpected failure is 500 `INTERNAL_ERROR` with no
    stack trace or internal detail;
  - list items carry `id`, the identifying fields and the governance fields `verification_status`,
    `reviewed_at`, `source_id`, never heavy fields (REQ-API-008); a detail carries every §10 field
    except `reviewer_id`, plus `source: {id, authority, document, source_type, version,
    effective_date}`; timestamps are UTC ISO-8601 with `Z` at second precision;
  - only served rows leave the repository; an existing but unserved row is reported as not found,
    exactly like an absent one;
  - `RESOURCE_NOT_FOUND` exists in the error catalog (404, "We couldn't find what you were looking
    for.", wording approved in Phase 2; it is not in §34) and is already mapped by the app to its
    not-found state (`mobile/lib/core/network/api_error_mapper.dart`).

## Source findings: the printed headings

The printed sub-headings of Part III in the approved source (ADR 0012, A1: the PDF with sha256
`4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b`), read with the Phase 5
extractor's own functions (centred heading lines between Articles) and confirmed against the
printed table of contents. PDF page = printed page + 31. This table records **what the source
prints**, including omitted Articles; it is not the set of database relations (see the next
section).

| # | Printed sub-heading (body) | Contents page entry | Articles printed under it (in order) | First page (PDF / printed) |
|---|---|---|---|---|
| 1 | General | General | 12, 13 | 37 / 6 |
| 2 | Right to Equality | Right to Equality | 14, 15, 16, 17, 18 | 37 / 6 |
| 3 | Right to Freedom | Right to Freedom | 19, 20, 21, 21A, 22 | 40 / 9 |
| 4 | Right against Exploitation | Right against Exploitation | 23, 24 | 45 / 14 |
| 5 | Right to Freedom of Religion | Right to Freedom of Religion | 25, 26, 27, 28 | 45 / 14 |
| 6 | Cultural and Educational Rights | Cultural and Educational Rights | 29, 30 | 46 / 15 |
| — | `* * * *` (note: "Sub-heading "Right to Property" omitted by s. 5, _ibid._ (w.e.f. 20-6-1979).") | (none) | 31 (omitted) | 47 / 16 |
| 7 | `[Saving of Certain Laws]` (inserted by the Forty-second Amendment, per its note) | Saving of Certain Laws | 31A, 31B, 31C, 31D (omitted) | 47 / 16 |
| 8 | Right to Constitutional Remedies | Right to Constitutional Remedies | 32, 32A (omitted), 33, 34, 35 | 50 / 19 |

Each of the 30 Part III Articles is printed under exactly one of these nine headings, eight titled
and one omitted. The Part title lines `PART III` and `FUNDAMENTAL RIGHTS` precede the first
sub-heading. **Not every Article belongs to a Learn module:** Article 31 is printed under the
omitted heading, which has no module (A1). It intentionally has no Learn module and remains in the
Articles explorer.

## Database relations derived from the headings

Under A7 and A8 below, the relations to be generated are:

| Module (`order_index`) | Linked Articles (`explains`) | Count | Printed but not linked |
|---|---|---|---|
| 1 General | 12, 13 | 2 | — |
| 2 Right to Equality | 14, 15, 16, 17, 18 | 5 | — |
| 3 Right to Freedom | 19, 20, 21, 21A, 22 | 5 | — |
| 4 Right against Exploitation | 23, 24 | 2 | — |
| 5 Right to Freedom of Religion | 25, 26, 27, 28 | 4 | — |
| 6 Cultural and Educational Rights | 29, 30 | 2 | — |
| 7 [Saving of Certain Laws] | 31A, 31B, 31C | 3 | 31D (omitted) |
| 8 Right to Constitutional Remedies | 32, 33, 34, 35 | 4 | 32A (omitted) |
| *(no module)* | — | — | 31 (omitted; omitted heading) |

**27 relations** link the eight modules to 27 Articles. Articles 31, 31D and 32A have no relation;
all three stay in the Articles explorer, which already shows them as omitted.

## Approved decisions (owner, 2026-10-10)

- **A1 No module for the omitted heading.** The `* * * *` heading has no printed title and gets no
  module. Article 31 (omitted) stays in the Articles explorer only.
- **A2 Titles verbatim from the body.** Each module title is the printed body sub-heading exactly,
  including the brackets of `[Saving of Certain Laws]`. Nothing is renamed, grouped or merged.
- **A3 Topic.** Every module's `topic` is `Fundamental Rights`.
- **A4 Eight modules in printed order.** Modules 1–8 above, with `order_index` 1–8 in printed
  order. **Deviation from §52.3:** the specification's target is "5–6 modules covering Fundamental
  Rights"; the source prints eight titled sub-headings, and none is merged or dropped to meet the
  figure.
- **A5 Not-found code.** An absent or unserved module is 404 `RESOURCE_NOT_FOUND`, the existing
  code. No `LEARNING_MODULE_NOT_FOUND` is added.
- **A6 Contract recorded here.** The list and detail contract below is recorded in this ADR only.
  `docs/purpose.md` is not modified and keeps its checksum.
- **A7 The `explains` convention.** A `content_relation` row reads as a sentence, "`from`
  `relation_type` `to`". The module → Article mapping is `(from_type = learning_module,
  relation_type = explains, to_type = article)`, read as **"the module explains the Article"**. The
  module's Articles are found through the existing `(from_type, from_id)` index. The schema stores
  this edge but enforces neither the endpoint types nor the direction, so **the loader and the
  validator enforce both** (see "Relation enforcement").
- **A8 Relation eligibility.** The heading table stays faithful to the source; relations are
  derived from it, not copied. A relation is generated only to an Article that is (a) one of the 30
  committed Part III records, (b) not marked `omitted`, and (c) served under the approved policy
  (`verified`, not superseded) in the database being loaded. No relation is created to Article 31,
  31D, 32A or any other omitted or unserved Article record.
- **A9 Content Reviewer for module records.** The project owner is the designated Content Reviewer
  for the eight module records and their relations. The owner confirms that the agent generates
  the records and that the owner will not manually edit their content before reviewing them, so
  the owner is not their author (REQ-REV-002).
- **A10 Review integrity.** The reviewer verifies both the module's metadata and its ordered
  Article mapping against the approved source. Any change to a module's canonical record or to its
  linked Article set invalidates that module's existing review fingerprint and requires a new
  independent review before it can be served again.

Earlier approvals carried into this slice: `purpose.md` v3.3 as the baseline; objectives and
bodies stay empty until a human authors them and a different human reviews them; branch
`feature/p06-learn`; this ADR is the slice's first commit.

## Relation enforcement (under A7 and A8)

The loader refuses to write, and the validator reports as a failure, any of the following:

- a relation touching a `learning_module` that is not `(learning_module, explains, article)`: no
  other relation type from a module, no other endpoint type, and no reversed edge
  `(article, explains, learning_module)`;
- an `explains` relation from a module whose `from_id` is not a loaded `learning_module` row, or
  whose `to_id` is not an `article` row (the endpoints have no foreign key, so dangling ids are
  checked explicitly);
- a link to an Article that fails A8: not among the committed records, marked `omitted`, or not
  served in that database;
- a module whose linked set differs from its committed set in the table above (the counts 2, 5, 5,
  2, 4, 2, 3, 4; 27 in all).

If a committed link's Article is missing or unserved in the target database, the loader **stops
and reports it**. It never silently drops or substitutes a link.

## Verification of the module records (under A9 and A10)

**What exists to verify.** In this slice a module record has no authored content: `objective` and
`body` are `NULL`. Everything else is transcribed from the source or fixed by an owner decision.
The records and their relations are generated by the agent, through the deterministic extractor.

**What the reviewer verifies, per module**, with the cited printed page open:

1. the `title` matches the printed body sub-heading character for character, brackets included
   (A2);
2. `order_index` is the heading's printed position among the eight titled headings (A4);
3. `topic` is `Fundamental Rights` (A3);
4. the linked Articles are exactly those printed under the heading, less any omitted Article
   (A8), with each number correct;
5. `source_id` is the approved source (P1), and `objective` and `body` are empty.

These are the REQ-REV-003 items that apply to transcription: Article numbers correct and nothing
added beyond the source. The items about simplification, language and disclaimers have nothing to
apply to, because no explanatory text exists.

**Who verifies.** The project owner, as the designated Content Reviewer (A9, §50.1), on the same
footing as OA1 for Article text. REQ-REV-002 holds because:

- **the agent generates the records** and never verifies them;
- **the owner does not edit them**: the owner reviews the generated records as committed, with no
  manual edits to their content beforehand. Choosing the policy (A1–A4, A7, A8) is not authoring a
  record.

If a record's content is ever edited by hand, whoever edits it becomes its author and cannot
verify it; a different Content Reviewer must.

**Review integrity (A10).** Each decision goes in a committed module review ledger
(`backend/data/processed/reviews/learn_modules.jsonl`, planned for commit 3). Each entry holds
the module's `order_index`, the review fingerprint, the reviewer's account, the decision and
notes. A rejection requires notes (REQ-REV-004). The fingerprint is the SHA-256 of the module's
canonical committed record, which covers both what the reviewer checks:

- the metadata: `title`, `topic`, `order_index`, the source reference, and `objective` and `body`
  (empty in this slice);
- the mapping: the ordered list of linked Article numbers.

Applying the ledger sets `verified`, `reviewer_id` and `reviewed_at` only where the fingerprint
matches the record being applied (the OA17 pattern), and records a `content_review` row
(REQ-REV-005). Any change to a module's canonical record or to its linked Article set, including
adding, removing or reordering an Article, changes the fingerprint. The existing review then no
longer applies, the ledger check and the validator fail for that module, and it needs a new
independent review before it is verified or served again. Extraction and loading never verify
anything, and never carry a review across a changed record.

**Authored objectives and bodies (deferred).** When they are written, they are derived content.
Their author, whoever that is, including the owner, must not verify them (REQ-REV-002); a
different Content Reviewer must. If no second reviewer is available, they stay `NULL`
(REQ-REV-006). If an LLM drafts them, they need an `origin` column first (REQ-CNT-004), which the
table lacks.

## Proposals P1–P6 (approved 2026-10-10)

- **P1 Source and provenance.** `source_id` is the approved Constitution source row (ADR 0012,
  A1).
- **P2 Article order within a module.** Linked Articles are listed in printed order, which is the
  Articles list order (numeric prefix, then suffix: 21 < 21A < 22).
- **P3 No invented teaching content.** `objective` and `body` stay `NULL`. No LLM drafts them:
  Learn is not LLM-enabled (§4), and `learning_module` has no `origin` column. The API returns
  `null`; the app shows nothing for an empty field.
- **P4 Generation and loading.** The records are produced deterministically by extending the
  Phase 5 extractor (committed output plus a manifest entry, `--verify` byte-identical) and loaded
  as `draft` by the existing loader pattern, with the relation enforcement above. Verification
  follows "Verification of the module records".
- **P5 Development database only.** Modules are loaded and verified in the development database.
  Nothing is loaded into staging or production by this slice.
- **P6 Mobile navigation.** Learn sits beside the Articles explorer in the existing navigation
  component; Articles stays at `/`. A module's Articles open the existing Article detail
  (`/articles/:id`), so nothing of the explorer is duplicated.

## API contract (recorded under A6)

Both routes follow the existing content-read conventions above, in the same order: bearer
authentication (401 first), request validation (400, not counted), the "Content reads" limit
(300 per minute per user, `X-RateLimit-*`, 429 `RATE_LIMITED`), then the query. Both keep
`Cache-Control: no-store` (REQ-SEC-011); caching is deferred to the offline slice. Errors use the
§9.2 envelope; a 500 is `INTERNAL_ERROR` with no stack trace or internal detail. OpenAPI names the
400 envelope and a `default` error response, as the content routes do.

**Served.** A module is served when it is `verified` (it has no supersession columns, and
`superseded` is a separate status). Through a module, the API returns only Articles reached by an
`explains` relation that are themselves served: `verified` and not superseded. An unserved module
is 404 `RESOURCE_NOT_FOUND`, indistinguishable from an absent one (A5).

**`GET /api/v1/learn/modules`**

- Parameters: `page` and `page_size` only (§9.4). No filters and no sorts. Any other parameter, a
  repeated one, or an out-of-range value is 400 `VALIDATION_FAILED`, never echoing the value.
- Order: `order_index`, ties on `id`.
- Item (identifying and governance fields only; no `objective` or `body`, REQ-API-008):

```json
{ "data": [ { "id": "uuid", "title": "Right to Equality", "topic": "Fundamental Rights",
    "order_index": 2, "article_count": 5, "verification_status": "verified",
    "reviewed_at": "2026-10-10T12:00:00Z", "source_id": "uuid" } ],
  "meta": { "page": 1, "page_size": 20, "total": 8, "has_next": false } }
```

`article_count` counts the module's linked, served Articles (for example 3 for module 7).

**`GET /api/v1/learn/modules/{id}`**

- A malformed `{id}` is 400 `VALIDATION_FAILED`; an absent or unserved module is 404
  `RESOURCE_NOT_FOUND`.
- The detail is every §10 field of `learning_module` except `reviewer_id`, plus its source and its
  linked, served Articles (each with the Articles list's identifying fields only, no
  `official_text`; the app opens the Article detail for the text):

```json
{ "data": { "id": "uuid", "title": "[Saving of Certain Laws]", "topic": "Fundamental Rights",
    "order_index": 7, "objective": null, "body": null, "verification_status": "verified",
    "reviewed_at": "2026-10-10T12:00:00Z", "source_id": "uuid",
    "created_at": "2026-10-10T12:00:00Z", "updated_at": "2026-10-10T12:00:00Z",
    "source": { "id": "uuid", "authority": "…", "document": "…", "source_type": "constitution",
      "version": "…", "effective_date": "…" },
    "articles": [ { "id": "uuid", "number": "31A", "part": "III", "chapter": null,
      "title": "…" } ] },
  "meta": {} }
```

Module 7's `articles` are 31A, 31B and 31C; 31D is omitted and not linked (A8).

**Gates for the API:**

- the G1-style suite: success, 404, malformed id, pagination bounds, unknown and repeated
  parameters, 401, rate limit, verified-only (module and Article), no heavy fields, no stack trace
  in a 500;
- no N+1 (REQ-PERF-004): the list costs a constant number of statements whatever its size, and the
  detail a constant number whatever its Article count;
- p95 ≤ 300 ms at 8 concurrent by the Phase 4 method; the largest response measured against
  512 KB.

## Mobile (approved 2026-10-10)

- **Learn list and module screens**, each with the REQ-FE-003 states: initial, a layout-matched
  skeleton, success, a retryable error with "Try again", and a non-retryable not-found with "Back to
  Learn". Titles appear exactly as served, brackets included. A null objective or body is not
  shown.
- **Navigation:** a Learn destination beside Articles; a module's Article row opens the existing
  Article detail, and Back returns to the module, then to Learn.
- **Accessibility:** labelled 48 dp targets, a logical reading order, 200% text without overflow,
  both themes, and the flutter_test guidelines as in Phase 5 (REQ-A11Y-003/004/005/008).
- **Tests:** unit, widget and end-to-end over the scripted API with the committed records; the
  coverage gates (70% overall, 80% domain and application).

## Owner inputs required before implementation

None outstanding: P1–P6 and the mobile plan are approved, and A9 and A10 settle the Content
Reviewer and review integrity (see "Owner approval").

## Deferred (not in this slice)

- **Progress marking** (`POST /progress/events`, `GET /progress`, `progress_item`), and with it
  the API mapping of `learning_module` to the §25 term `learn_module` (ADR 0010 C2, P5-C1): the
  next slice.
- **Offline tolerance:** Drift (frozen stack, §31) for caching opened modules and a pending-events
  queue (REQ-CACHE-002–010): a later slice. Phase 6's exit gate needs both, so it is **not met** by
  this slice.
- Authored objectives and bodies (with an independent reviewer, as above), XP, recommendations,
  and any other module.
- Any `purpose.md` update (v3.4), for example recording this contract or the relation convention
  in the specification, or a module-specific not-found code: only under separate approval.

## Risks

- **Deadline (15 October 2026):** this slice is realistic; the progress slice is tight; the offline
  slice, and so the Phase 6 exit gate, is unlikely by then.
- **Thin learning value until authored content exists:** modules give the order and grouping the
  source prints, not explanations.
- **Reviewer availability:** the owner is the only designated Content Reviewer (A9). If the owner
  cannot review, or a record is hand-edited and needs a different reviewer, the modules stay
  `draft` and nothing is served; the bar is not lowered (REQ-REV-006).
- **Re-review on change (A10):** any later change to a module record or its Article set, such as
  a superseded Article, voids that module's review, so it is no longer served until re-reviewed.
- **The relation convention lives in application code, not the schema:** the database accepts any
  type pair and direction, so a write that bypasses the loader could store an invalid edge. The
  validator, run in CI stage 12, is the check.
- **A generic not-found code:** `RESOURCE_NOT_FOUND` is also what an unknown route returns, so a
  client cannot tell a missing module from a wrong path. Both are the app's not-found state, so the
  user sees the same outcome.
- **The contract lives outside the specification** (A6): §9.8 does not cover Learn, so this ADR
  is its only record until a separately approved v3.4.
- **CI change:** extending stage 12 to load and validate the modules changes the workflow and
  needs approval.

## Open findings carried forward (not resolved here)

An inert `AppChip` reads its label twice; ADR 0009's TalkBack limitation; OA9 and OA10 as
recorded in ADR 0012; branch protection unavailable on the current GitHub plan (ADR 0004); two
development refresh-token sessions expiring on 2026-11-04 and 2026-11-09 (UTC). Future device
harnesses sign out at the end of every run and verify the logout.

## Acceptance criteria (this slice)

- The module records are generated deterministically from the approved PDF, committed, and
  `--verify` reproduces them byte for byte. There are exactly eight, and their titles and order
  match the heading table (A1–A4).
- There are exactly 27 relations, all `(learning_module, explains, article)`, matching the
  relations table. None links Article 31, 31D or 32A.
- The loader is idempotent, never overwrites a verified module, and enforces A7 and A8. The
  validator fails on any violation listed under "Relation enforcement".
- Each module is verified only through the ledger, by the owner as designated Content Reviewer
  (A9), against the unedited generated record, in the development database only.
- A test proves A10: changing a module's metadata or its linked Article set changes the
  fingerprint, and the existing review no longer applies.
- Both endpoints meet the contract and the API gates above.
- The app shows Learn → module → Article detail and back, with all states, accessibility, and no
  invented text; CI is green in all six groups on every pushed commit.

## Commit boundaries

1. `docs(adr)`: this record, with the owner's approval.
2. `feat(content)`: extract the modules from the printed sub-headings (output, manifest, tests).
3. `feat(content)`: load the modules and relations as drafts; relation enforcement; the module
   ledger and validator; CI stage 12.
4. `feat(content)`: the owner's module review applied (development database).
5. `feat(learn)`: the Learn read API.
6. `feat(learn)`: the mobile data layer.
7. `feat(learn)`: the Learn screens, routes and navigation.
8. `test(learn)`: end-to-end and accessibility.
9. `docs(evidence)`: the slice's evidence.

Each commit: local gates, owner approval, push, six green CI groups, before the next.

## Owner approval (2026-10-10)

The project owner reviewed this record and approved it on 2026-10-10:

1. Proposals P1–P6 and the mobile implementation plan are approved.
2. The project owner is the designated Content Reviewer for the eight module records (A9).
3. The agent generates the records; the owner will not manually edit generated record content
   before reviewing it (A9).
4. The review covers both the module metadata and the ordered Article mapping, against the
   approved Constitution source (A10).
5. Any change to a module's canonical record or Article set invalidates its review fingerprint and
   requires a new review (A10).
6. Relations use `(learning_module, explains, article)`, meaning "the module explains the Article"
   (A7).
7. Exactly 27 relations are generated; Articles 31, 31D and 32A are not linked (A8).
8. `docs/purpose.md` v3.3 stays byte-for-byte unchanged (sha256
   `5d81fed016978f460a74a2d92369f62789396eee9b4c596da60c2469842fdca4`).

**This record is Accepted.**

## Addendum: relation eligibility at load and review, order, duplicates (2026-10-11)

Appended under ADR 0001 (append-only): nothing above this section is edited. Owner decisions
of 2026-10-11, made while planning commit 3.

### Context

A8 (c) requires a linked Article to be served "in the database being loaded", and "Relation
enforcement" says the loader stops if a committed link's Article is missing or unserved. CI
stage 12 loads the Part III Articles as drafts and never applies reviews, so no Article is
served there: under that wording the module loader could never run in CI, and CI would never
check the modules or their relations.

### Decisions

- **R1 Load.** The loader links a module only to an Article that is (a) one of the 30 committed
  Part III records, (b) not marked `omitted`, and (c) loaded for the approved source and
  identical to its committed record. It does not require the Article to be verified. If a
  committed link's Article is missing or differs, the loader stops and reports it; it never
  drops or substitutes a link. This replaces A8 (c) and the last paragraph of "Relation
  enforcement" for loading.
- **R2 Review.** Approving a module is refused unless every one of its linked Articles is
  `verified` and not superseded when the decision is applied.
- **R3 Validation.** The validator fails any `verified` module that has a linked Article that
  is not `verified`, or is superseded.
- **R4 Serving (existing behaviour only).** No Learn route exists yet: nothing in the
  application reads `learning_module` or `content_relation`, so no learning module is
  currently served. The existing Articles API serves only Articles with
  `verification_status = verified` and `superseded_by_id IS NULL`
  (`app/repositories/articles_repo.py`, REQ-CNT-003). Implementing module serving and serving
  Articles through Learn modules under the approved API contract is separate follow-up work
  (Commit 5), not part of this addendum.
- **R5 Order.** `content_relation` has no order column, and none is added (no migration). The
  committed record's `article_numbers` is the canonical order; the served order is derived from
  the Articles list order (P2). The database check is exact membership: a missing, extra,
  reversed, wrong-type, wrong-endpoint or dangling relation fails.
- **R6 Module slots.** With no database constraint on `(source_id, order_index)`, the loader and
  the validator enforce exactly one module per slot 1–8; write runs lock the source row for
  their transaction.
- **R7 Duplicate decisions.** A repeated decision, or any decision for a module after its
  approval, is refused. A rejection followed by an approval, in that order, is allowed while
  the fingerprint still matches the committed record.

### Unchanged

A1–A10 otherwise, P1–P6, the 27 relations, Articles 31, 31D and 32A never linked, the owner as
designated Content Reviewer (A9) and review integrity (A10). `docs/purpose.md` v3.3 is not
modified.
