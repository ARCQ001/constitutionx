# ADR 0012 — Phase 5 content API decisions

- **Status:** Accepted (owner approval 2026-10-02, recorded in the appended section "Owner approval")
- **Date:** 2026-10-02
- **Phase:** 5 (core content APIs)
- **Decision owner:** project owner
- **Requirements:** REQ-PHZ-001 (Phase 5 gate), REQ-PHZ-002, REQ-SHIP-006, REQ-API-001–008,
  REQ-API-010/012, REQ-CNT-001–009, REQ-REV-001–006, REQ-ING-002/005, REQ-DB-003,
  REQ-PERF-001–005, REQ-FE-001/003/004/010/011, REQ-UIX-008/010, REQ-ERR-003, REQ-SEC-011,
  REQ-AGT-003/011/013, REQ-GIT-015, REQ-CI-002

## Context

Section 42 sets the Phase 5 gate: "Articles/Cases/Institutions/Concepts read APIs with
pagination + provenance". Section 52.3 narrows the first release to **Part III only,
about 30 Articles, verified**, and to a small read-only seed for Cases, Institutions
and Concepts.

Phase 5 also inherits these open items:

| From | Item |
|---|---|
| ADR 0006 | Swap the mobile `articleRepositoryProvider` to the remote implementation, and delete `empty_article_repository.dart` in the same change |
| ADR 0007 | `notFound` becomes reachable with detail screens. Phase 5 defines its action and must not inherit the deferral |
| ADR 0008 | Measure the screen-transition budget on a physical device. Owner decision, **Option A**: see "Owner decisions already taken" |
| ADR 0011 | D13 is revisited once `notFound` is reachable. Step 2 of ADR 0008 is observed on a device once Articles loads through a repository that takes time, together with a re-measurement of step 1 |
| ADR 0010 | C2 (the `content_type` API mapping), C7 (supersession links), C11 (workload indexes) |
| Phase 2 evidence | Sort and filter parsing (REQ-API-006, second half); OpenAPI advertising 422 where the API returns 400 |

This record proposes the decisions Phase 5 needs. It does not change
`docs/purpose.md`, ADR 0008, ADR 0011, any migration or any code.

## Owner decisions already taken

| # | Decision |
|---|---|
| O1 | Phase 4 is merged into `develop` (PR #6), and Phase 5 branches from that merge |
| O2 | `constitution_of_india.pdf` is the authoritative Constitution source |
| O3 | **ADR 0008, Option A.** If real Article content is painted before any skeleton, that real content counts as acceptable first content. No artificial delay is added to force a skeleton to appear. Physical-device evidence is still required before ADR 0008 is formally closed |

## Source findings

The file was inspected read-only, outside the repository. Nothing was extracted into
the repository and nothing was ingested.

| Property | Finding |
|---|---|
| SHA-256 | `4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b`. Three local copies are byte-identical |
| Size, pages | 2,684,622 bytes; 402 PDF pages |
| Cover | "THE CONSTITUTION OF INDIA [As on 1st May, 2026]"; Government of India, Ministry of Law and Justice, Legislative Department |
| Preface | "sixth pocket size edition … in the diglot form", amendments incorporated "up to the Constitution (One Hundred and Sixth Amendment) Act, 2023"; the footnotes give the amending Acts |
| Text layer | English only: no Devanagari in the body, despite "diglot" in the preface |
| PDF metadata | Producer `iLovePDF`, modified `2026-06-12`, no title. The file has been re-processed by a third-party tool, so its origin cannot be confirmed from the file itself (owner input 3) |
| Part III location | PDF pages 37–51, which are printed pages 6–20 (printed page = PDF page − 31) |

### Part III inventory: 30 headings (27 in force, 3 omitted)

The notes column summarises the source's footnotes. It is not the text that would be served.

| No. | Heading as printed in the body | PDF p. (printed) | Source notes |
|---|---|---|---|
| 12 | Definition | 37 (6) | — |
| 13 | Laws inconsistent with or in derogation of the fundamental rights | 37 (6) | cl. (4) ins. 24th Amdt 1971 |
| 14 | Equality before law | 37 (6) | — |
| 15 | Prohibition of discrimination on grounds of religion, race, caste, sex or place of birth | 37–39 (6–8) | cl. (4) 1st Amdt 1951; (5) 93rd 2005; (6) and Explanation 103rd 2019 |
| 16 | Equality of opportunity in matters of public employment | 39–40 (8–9) | (3) words 7th 1956; (4A) 77th 1995, words 85th 2001; (4B) 81st 2000; (6) 103rd 2019 |
| 17 | Abolition of Untouchability | 40 (9) | — |
| 18 | Abolition of titles | 40 (9) | — |
| 19 | Protection of certain rights regarding freedom of speech, etc. | 40–42 (9–11) | (1)(c) words 97th 2011; (1)(f) omitted, 44th 1978; (2) subs. 1st 1951; words 16th 1963; (5) words 44th; (6) words 1st |
| 20 | Protection in respect of conviction for offences | 42 (11) | — |
| 21 | Protection of life and personal liberty | 42 (11) | — |
| 21A | Right to education | 42 (11) | ins. 86th 2002 (w.e.f. 1-4-2010) |
| 22 | Protection against arrest and detention in certain cases | 42–44 (11–13) | **Pending:** cl. (4) and (7) changes by 44th 1978 s. 3, "date yet to be notified" |
| 23 | Prohibition of traffic in human beings and forced labour | 45 (14) | — |
| 24 | Prohibition of employment of children in factories, etc. | 45 (14) | — |
| 25 | Freedom of conscience and free profession, practice and propagation of religion | 45 (14) | — |
| 26 | Freedom to manage religious affairs | 45–46 (14–15) | — |
| 27 | Freedom as to payment of taxes for promotion of any particular religion | 46 (15) | — |
| 28 | Freedom as to attendance at religious instruction or religious worship in certain educational institutions | 46 (15) | — |
| 29 | Protection of interests of minorities | 46 (15) | — |
| 30 | Right of minorities to establish and administer educational institutions | 46–47 (15–16) | (1A) ins. 44th 1978 |
| 31 | [Compulsory acquisition of property.] | 47 (16) | **Omitted**, 44th 1978 s. 6 (w.e.f. 20-6-1979) |
| 31A | Saving of laws providing for acquisition of estates, etc. | 47–49 (16–18) | ins. 1st 1951; (1) subs. 4th 1955; words 44th; proviso 17th 1964; (2)(a) 17th; "Tamil Nadu" 1968 Act; words 4th |
| 31B | Validation of certain Acts and Regulations | 49 (18) | ins. 1st 1951 |
| 31C | Saving of laws giving effect to certain directive principles | 49 (18) | ins. 25th 1971; words 42nd s. 4 (declared invalid, *Minerva Mills*); words 44th; **words in italics struck down** (*Kesavananda Bharati*) |
| 31D | [Saving of laws in respect of anti-national activities.] | 49 (18) | ins. 42nd 1976; **omitted**, 43rd 1977 (w.e.f. 13-4-1978) |
| 32 | Remedies for enforcement of rights conferred by this Part | 50 (19) | — |
| 32A | [Constitutional validity of State laws not to be considered in proceedings under article 32.] | 50 (19) | ins. 42nd 1976; **omitted**, 43rd 1977 (w.e.f. 13-4-1978) |
| 33 | Power of Parliament to modify the rights conferred by this Part in their application to Forces, etc. | 50 (19) | subs. 50th 1984 |
| 34 | Restriction on rights conferred by this Part while martial law is in force in any area | 51 (20) | — |
| 35 | Legislation to give effect to the provisions of this Part | 51 (20) | — |

### Extraction hazards (each verified on the file)

| # | Hazard | Consequence |
|---|---|---|
| H1 | Footnote markers are 6 pt superscripts that plain-text extraction glues to the next token: "731D." is marker 7 followed by Article 31D, and "132A." is marker 1 followed by Article 32A | A plain-text parser invents the Article numbers 731D and 132A (REQ-AGT-003). Markers must be told apart by font size |
| H2 | Italics carry legal meaning: footnote 6 on Article 31C says "the words in italics struck down", and those words are set in `TimesNewRomanPS-ItalicMT` | Plain text loses which words were struck down, which misstates the law. Italics must be kept |
| H3 | Article 22's pending 44th-Amendment notes are marked with a Symbol-font asterisk (`SymbolMT`, U+F02A), not a number | Without the font information the marker disappears and the note loses its anchor |
| H4 | Footnote numbers restart on every page, and Articles cross pages: Article 16 has two notes numbered 1. A bracket can open on one page and close on the next (Article 15(6)) | Notes must be keyed by page and marker, then renumbered within each Article |
| H5 | The text contains evident misprints, for example "Dehli" in the Article 22 pending-amendment note | Reproduce the text as printed. Never correct the source silently |
| H6 | Part III has sub-headings ("General", "Right to Equality" and so on), not chapters. The sub-heading "Saving of Certain Laws" was inserted by the 42nd Amendment, and "Right to Property" was omitted by the 44th (marker 2 on printed p. 16) | Sub-heading notes belong to no Article |
| H7 | The table of contents and the body differ in places: "Saving of Laws" in the contents against "Saving of laws" in the body for 31A | The body heading wins; the contents are used only for omitted Articles (A2) |

## Decisions proposed (A1–A6)

### A1 — Source identity and the `content_source` row

One `content_source` row:

| Column | Value |
|---|---|
| `authority` | Government of India, Ministry of Law and Justice, Legislative Department |
| `document` | The Constitution of India |
| `source_type` | `constitution` |
| `version` | `2026-05-01` ("As on 1st May, 2026"; sixth pocket size edition; amendments up to the 106th Amendment Act, 2023) |
| `effective_date` | `2026-05-01` |
| `checksum` | `sha256:4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b` |
| `retrieved_at` | Owner input 3 |
| `licence_note` | Owner input 2. **Nothing is ingested while it is empty** (REQ-CNT-007) |

The PDF itself stays git-ignored (`backend/data/source_documents/*`, REQ-GIT-015).
Every tool verifies the checksum before it reads the file and refuses on a mismatch.

### A2 — Article scope and field rules

- **30 rows:** the 27 Articles in force plus the 3 omitted ones (31, 31D, 32A).
  Leaving the omitted Articles out would leave the numbering gaps unexplained.
- `number`: as printed, for example `21A`, and must match `^[0-9]{1,3}[A-Z]{0,2}$`.
  `part` is `III`. `chapter` is `NULL`, because Part III has no chapters. The sub-headings
  are not stored: there is no column for them, and storing them in `chapter` would
  break REQ-DOC-007.
- `title`: the body heading as printed, without its trailing full stop. For the three
  omitted Articles the title is taken from the **table of contents**, which prints
  "—Omitted." (for example "Compulsory acquisition of property —Omitted."). That way
  a list entry can never read as a right currently in force, and the title is still
  checkable against the source.
- `simplified_explanation` and `key_points` stay `NULL` in Phase 5. They are derived
  content and need their own author, separate from their reviewer (REQ-REV-002); that is
  a later, separate decision.

*Rejected alternative:* 27 rows only. It is simpler, but it hides the omissions.

### A3 — How `official_text` is represented (no schema change)

`official_text` holds the **whole Article as printed, starting with its number and
heading**. Opening amendment brackets such as `[21A. …` stay intact. The format is a
small, fixed grammar that the loader validates and the app renders:

- One paragraph per printed clause, sub-clause, proviso or Explanation. Line wraps are
  joined, and nothing else is changed (H5).
- Square brackets and omission asterisks stay as printed.
- An italic run is written `_…_` (H2).
- Each footnote or pending-amendment marker becomes `[^n]`, numbered 1…k in order of
  appearance within the Article (H1, H3, H4).
- After the body comes a line `---`, then one `[^n]: <note text as printed>` per note.
  Pending amendments keep their printed "(date yet to be notified)".
- Notes on sub-headings (H6) belong to no Article. They are recorded in the manifest,
  not served.

The app renders this with its own small parser, and adds no Markdown package
(REQ-AGT-011).

*Rejected alternatives:*

- Plain text with the notes dropped. This loses the amendment provenance and the 31C
  italics.
- A new `article.notes` JSONB column. That is a schema change and a section 11 change
  (§41.4 items 1 and 5); it can be proposed later if the in-text notes prove limiting.

### A4 — Extraction and loading pipeline

1. `backend/scripts/extract_part_iii.py` reads the PDF from a path given as an
   argument, checks its checksum, and extracts PDF pages 37–51 at **span level**, using
   font size, italics and the Symbol font. It writes
   `backend/data/processed/part_iii_articles.jsonl` (one Article per line) and a
   manifest entry: checksum, page range, extractor version, parameters and per-Article
   page ranges. The output is deterministic, so a re-run is byte-identical.
   `--verify` re-extracts and compares with the committed file.
2. **Dependency, owner input 5:** `pdfminer.six` (MIT licence), pinned after checking
   its current release (§0.6), as a script-only extra that `app/` never imports.
   PyMuPDF was used for this inspection only, outside the repository. It is **not**
   proposed, because of its AGPL licence.
3. The extraction file is committed. The PDF is not.
4. `backend/scripts/load_articles.py` is idempotent and supports `--dry-run`. It loads
   rows at `draft` and **never overwrites a `verified` row** (REQ-CNT-005); a changed
   text becomes a new row, and the old one is superseded. It validates the A3 grammar
   and the expected set of 30 numbers. It writes a verification report (REQ-ING-005).
5. CI stages 11 and 12 load the committed file into the migrated database as drafts.
   `validate_seed.py` gains these checks:
   - the A3 grammar;
   - the number format;
   - a `verified` row has a `reviewer_id`, a `reviewed_at` and an approving
     `content_review` row (REQ-CNT-009).
6. The PDF is not in git, so CI cannot re-extract. The `--verify` run happens locally,
   and its output goes into the Phase 5 evidence. No test is skipped (REQ-CI-002).

The constitutional text never appears in Python or Dart source (REQ-ING-002). Test
fixtures use visibly synthetic strings, never text that looks like real law.

### A5 — Verification and review

- **Only `verified` rows that are not superseded are served** (REQ-CNT-003). Until rows
  are reviewed, the API honestly returns an empty list.
- The verifier is a named human **Content Reviewer** (owner input 4) with the printed
  page open, using the REQ-REV-003 checklist items that apply to verbatim text. The
  extraction author (the agent) never verifies its own output (REQ-REV-002).
- Decisions go in a committed review ledger,
  `backend/data/processed/reviews/part_iii.jsonl`. Each entry holds the Article number,
  the SHA-256 of the exact text reviewed, the reviewer's account email, the decision,
  notes (mandatory for a rejection, REQ-REV-004) and a timestamp.
- The loader applies the ledger. It appends `content_review` rows (`submitted`, then
  `approved` or `rejected`) and moves the status `draft → in_review → verified`. It
  **refuses an entry whose hash no longer matches the text**. The same reviewed decision
  is therefore reproducible in every environment, and is auditable in git.
- No bulk marking (REQ-REV-005). If review capacity runs short, fewer Articles ship
  verified; the bar is not lowered (REQ-REV-006).

### A6 — Cases, Institutions and Concepts, and the mobile scope

- All four read APIs are built and tested. **Cases, Institutions and Concepts have no
  production rows in Phase 5.** Cases need judgment sources with licences; Institutions
  and Concepts are derived content that needs authoring and review. None of that exists,
  and none is invented (REQ-AGT-003). Their tests use synthetic fixtures. The small seed
  in section 52.3 follows once sources are approved (owner input 6).
- Phase 5 mobile work covers **Articles only**:
  - the ADR 0006 swap;
  - paginated list loading;
  - the Article detail screen and its route;
  - the A3 renderer.

  Screens for Cases, Institutions and Concepts belong to Phase 9 (Explorers). There is
  no Drift cache before Phase 19.

## API contract

Base path `/api/v1` (§9.1). Every endpoint returns the §9.2 envelope and requires a
bearer token (the Phase 4 dependency, with the same account-status checks as
`/auth/me`). Section 9.6 keys "Content reads 300/min" by user, so it presupposes an
authenticated caller.

| Endpoint | Filters (allow-listed) | Sorts (allow-listed) | Default sort |
|---|---|---|---|
| `GET /articles` | `part` (`^[IVXL]+[A-Z]?$`), `number` (exact, A2 pattern) | `number`, `-number` | `number` |
| `GET /cases` | `year` (integer) | `name`, `-name`, `year`, `-year` | `name` |
| `GET /institutions` | — | `name`, `-name` | `name` |
| `GET /concepts` | — | `name`, `-name` | `name` |
| `GET /{articles,cases,institutions,concepts}/{id}` | — | — | — |

- **Pagination** uses the existing `page_params`: default 20, maximum 100
  (REQ-API-006/007). An unknown query parameter, a filter value that does not match its
  pattern, or a sort outside the allow-list returns `400 VALIDATION_FAILED`, with a
  `details[].field` naming the parameter but never echoing the value. A malformed `{id}`
  returns 400 as well.
- **Article order:** by the numeric prefix, then the suffix, then `id`, in SQL
  (`substring(number from '^[0-9]+')::int, number, id`), so 21 < 21A < 22. Every sort
  breaks ties on `id`, so pages are stable.
- **List items** omit heavy fields (REQ-API-008).
  - Article: `id`, `number`, `part`, `chapter`, `title`, `verification_status`,
    `reviewed_at`, `source_id`.
  - Case: `id`, `name`, `year`, plus the same governance fields.
  - Institution and Concept: `id`, `name`, plus the same governance fields.
- **Detail** returns every section 10 field of the entity except `reviewer_id`, plus
  `source`: `{id, authority, document, source_type, version, effective_date}`. For
  Articles it also returns `supersedes_id` and `superseded_by_id`. The reviewer's user
  id is not exposed: provenance is the source and the review state, not a person's
  account.
- **Not found:** `ARTICLE_NOT_FOUND`, `CASE_NOT_FOUND`, `INSTITUTION_NOT_FOUND` and
  `CONCEPT_NOT_FOUND`, each 404 with the already-approved `RESOURCE_NOT_FOUND` message
  (§9.2 uses `ARTICLE_NOT_FOUND` as its example). A row that exists but is not
  served (not `verified`, or superseded) is reported as not found.
- **Rate limit:** a fourth group, `content_read`, at 300/min per user (§9.6).
- **Caching:** responses keep `Cache-Control: no-store` (REQ-SEC-011, authenticated).
  The `ETag` that REQ-PERF-003 asks for "on immutable content" conflicts with that, and
  is deferred to Phase 19, where Drift revalidates by `version` (REQ-CACHE-003).
  Recorded as conflict P5-C2. There is no Redis content cache unless the p95 measurement
  misses its budget.
- **OpenAPI:** the content routes document `400 VALIDATION_FAILED`, not FastAPI's 422,
  which closes Phase 2 observation 6.
- **No `content_type` field** is exposed. ADR 0010 C2 is therefore not triggered by
  Phase 5, and stays open until the first endpoint that exposes one (bookmarks or
  progress).

### Mobile contract

- `RemoteArticleRepository`, together with a remote data source (Dio, a `CancelToken` on
  dispose, REQ-FE-010) and Freezed/json_serializable DTOs, maps the envelope onto
  `ArticleSummary` and a new `ArticleDetail`. `empty_article_repository.dart` is deleted
  in the same commit (ADR 0006), and its Phase 1 provider test is updated.
- The list loads the next page at about 70% scroll depth (REQ-PERF-003).
- `/articles/:id` sits behind the existing redirect guard. Its four states are tested
  (REQ-FE-003/004), and it shows the official text, the notes and a provenance block:
  the source document, version and verification label, never a raw enum (REQ-UIX-002).
- **ADR 0007 / D13:** the detail screen's non-retryable error, `notFound`, offers
  **"Back to Articles"**. An expired session cannot leave the user on this screen: a
  rejected refresh signs the user out (D17), and the guard redirects to sign-in. The list
  keeps "Sign in" (D13 unchanged for the list).
- **Note markers** are announced as "note n" (REQ-A11Y) and are not tap targets, so
  there are no sub-48 dp controls.

## Gates (the Phase 5 exit, REQ-PHZ-001)

| Gate | Passes when |
|---|---|
| G1 API | All 8 endpoints meet the contract above. Tests cover success, 404, pagination bounds, invalid filter and sort, unknown parameter, 401 without a token, the rate limit, verified-only serving and no heavy fields in lists (§36.2). Query-count tests prove there is no N+1 on the lists (REQ-PERF-004). Security tests cover injection on every filter and no stack trace in a 500 |
| G2 Data | The extraction file and manifest are committed. A local `--verify` run is byte-identical. All 30 numbers are present, with no 731D or 132A. The grammar is valid. The loader is idempotent and refuses to overwrite a verified row. CI stages 11 and 12 load and validate the file |
| G3 Verification | The review flow is proven end to end, with ledger and `content_review` rows. The owner-approved set is verified by the named reviewer (target: all 30). Every rejection has notes |
| G4 Mobile | Repository swapped and the empty one deleted. Pagination works. The detail screen's four states are tested. The `notFound` action is present. The renderer is tested for italics, notes and pending-amendment notes. The coverage gates are met |
| G5 Performance | Backend list and detail p95 ≤ 300 ms at 8 concurrent (the Phase 4 method), and the largest response is measured against 512 KB. On a physical mid-range device in a profile build: list → detail route push to first content ≤ 400 ms over several runs. ADR 0008 step 2 is judged under **Option A** (skeleton **or** real content in the first frame after the transition, never blank). The ADR 0011 carry-over is met (step 2 observed while the repository takes real network time; step 1 re-measured). List scroll jank < 1% |
| G6 Close | CI is green. `docs/evidence/phase5/` is complete. ADR 0008 is closed only on the G5 physical evidence. A results addendum is appended to this record. A PR to `develop` is opened |

## Implementation order (each step is a commit that can be tested on its own)

1. `docs(adr)`: this record. This is Step 0.
2. `build(backend)`: pin `pdfminer.six`, script-only, after owner input 5.
3. `feat(content)`: the extractor, manifest writer and A3 grammar validator, with
   synthetic-fixture tests.
4. `chore(data)`: commit the Part III extraction file and manifest, with the local
   `--verify` output. **Content review can start here**, in parallel with steps 5–9.
5. `feat(content)`: the loader (drafts, idempotent, supersession, ledger), the CI
   stage 11/12 load and the `validate_seed.py` checks.
6. `feat(api)`: Articles list and detail: schemas, repository, service, routes, error
   codes, the `content_read` group and the OpenAPI fix.
7. `feat(api)`: Cases, Institutions and Concepts, on the same pattern.
8. `test(api)`: N+1, security and authorization suites.
9. `feat(mobile)`: DTOs, the remote data source, the repository swap and deletion of
   the empty repository, and pagination.
10. `feat(mobile)`: the detail route and screen, the A3 renderer and the `notFound`
    action.
11. `chore(data)`: the reviewer's ledger entries, applied by the loader.
12. `docs(evidence)`: backend p95, device measurements (G5) and `docs/evidence/phase5/`.
13. `docs(adr)`: the results addendum; then the PR.

## Owner inputs required before implementation

1. Approve A1–A6, or choose the recorded alternatives.
2. **Licence note** for the `content_source` row, and confirmation that the extracted
   Part III text may be committed to this private repository, stored in the database
   and shown to users (REQ-CNT-007; §41.4 item 8).
3. **The PDF's origin:** where it was obtained (the official URL) and when. The file
   was re-processed by iLovePDF, so either confirm that it is the Legislative
   Department's publication or supply the original download. Its checksum is recorded
   above.
4. **The named Content Reviewer**, a human, and their account email. Ideally also a
   different person as submitter or Release Owner (§50.1).
5. **Approval of the dependency** `pdfminer.six` (REQ-AGT-011; §41.4 item 4).
6. **Acceptance that Cases, Institutions and Concepts ship with zero production rows**
   in Phase 5, with sources supplied later.
7. **Acknowledgement of conflicts P5-C1 and P5-C2 below**, and of the C2 deferral.
8. **Whether Phase 5 includes a `purpose.md` v3.3 update** recording the new
   `*_NOT_FOUND` codes in §34, the A3 grammar and the content response fields (§0.5,
   REQ-DOD-001). This record does not edit `purpose.md`.
9. **A physical device for G5**, as in Phase 4.

## Open conflicts recorded (not resolved here)

| # | Conflict | Phase 5 behaviour | Resolve by |
|---|---|---|---|
| P5-C1 | ADR 0010 C2 asked for the `content_type` API mapping "before Phase 5", but no Phase 5 endpoint exposes `content_type` | No mapping is made | The first endpoint that exposes it (Phase 6) |
| P5-C2 | REQ-SEC-011 (`no-store` on authenticated responses) against REQ-PERF-003 (`ETag`/`Cache-Control` on immutable content) | `no-store` kept, since security ranks first (§0.3); ETag deferred | Phase 19, or a specification update |
| P5-C3 | Section 52.3 asks for a small seed of Cases, Institutions and Concepts, but no approved source exists | APIs only, zero rows (A6) | When sources are approved |

## Consequences

- No constitutional text enters the database or the app until the licence note exists
  and a named human has verified it.
- The omitted Articles, amendment notes, struck-down words and pending amendments are
  served exactly as the source prints them, with no schema change.
- ADR 0008 can be closed in Phase 5 under Option A, but only with physical evidence.

## Owner approval (2026-10-02)

Appended under ADR 0001 (append-only). Nothing above this section has been edited
except the status line. Where an approval narrows or amends a proposal above, this
section governs.

### Approvals as given

| # | Owner approval | Effect on this record |
|---|---|---|
| OA1 | The owner is the named **Content Reviewer** for all Constitution Article verification | Resolves owner input 4. The extraction author (the agent) is never the reviewer, so REQ-REV-002 holds |
| OA2 | **A1–A6 approved exactly as proposed** | Resolves owner input 1. The API contract and gates above are approved, subject to OA9 and OA10 |
| OA3 | "Option A" approved. The §30.1 first-content gate is the **first painted destination frame, showing either the skeleton or real content, with non-zero destination opacity**. ADR 0008 step 2 is superseded **only if** its approved first-painted skeleton observation is actually demonstrated | Refines O3; see "Interpretations recorded" below. ADR 0008 is not edited here |
| OA4 | The Constitution source PDF is approved | Resolves owner input 3; see A1 values below |
| OA5 | Source: Government of India, Ministry of Law and Justice, Legislative Department, "The Constitution of India [As on 1st May, 2026] 2026" | The citation of the A1 row |
| OA6 | Part III is the Phase 5 Article dataset | Confirms A2 |
| OA7 | No fabricated or placeholder Article text | Confirms A4 and A6 (REQ-AGT-003, §41.5) |
| OA8 | Cases, Institutions and Concepts: no content rows in Phase 5 | Resolves owner input 6 and P5-C3 for Phase 5 |
| OA9 | The Phase 5 gated device path is **Sign-in → Articles list only** | Amends G5; see below |
| OA10 | No cache implementation in Phase 5. Caching of authenticated responses stays deferred to Phase 19 | Confirms P5-C2. Amends the API contract: no Redis content cache even if p95 misses its budget. A miss stops the work and is reported, as a failed gate |
| OA11 | Physical device: POCO M4 Pro, Android 13, 90 Hz, with the same device and protocol family as Phase 4 | Resolves owner input 9 |
| OA12 | `purpose.md` v3.3 update: **yes** | Resolves owner input 8; scope below |
| OA13 | `pdfminer.six` approved, **only** for deterministic PDF text extraction | Resolves owner input 5 (REQ-AGT-011) |
| OA14 | The PDF must not be committed to git | Confirms A1 (REQ-GIT-015) |
| OA15 | Extracted Article content may be committed, stored and served; the owner has approved the source and its use in the project | Resolves owner input 2 (REQ-CNT-007); the licence note is below |
| OA16 | Every Article is reviewed by the owner before it can be marked `verified` | Confirms A5. Extraction success never verifies anything |
| OA17 | Each verification record is tied to the exact fingerprint of the extracted text that was reviewed | Confirms A5's ledger hash rule |

### A1 values, as approved

| Column | Value |
|---|---|
| `authority` | Government of India, Ministry of Law and Justice, Legislative Department |
| `document` | The Constitution of India |
| `source_type` | `constitution` |
| `version` | `2026-05-01` |
| `effective_date` | `2026-05-01` |
| `checksum` | `sha256:4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b` |
| `retrieved_at` | `NULL`. The column is nullable and no retrieval time was supplied; a local file timestamp is not evidence of retrieval |
| `licence_note` | "Approved by the project owner on 2026-10-02 (ADR 0012) as the authoritative source for ConstitutionX: Government of India, Ministry of Law and Justice, Legislative Department, The Constitution of India [As on 1st May, 2026] 2026. Extracted text may be committed, stored and served within the project. The source PDF is not redistributed and is not committed to git." |

### Interpretations recorded

- **The "A3" label.** The owner's approval titled "A3: OPTION A" describes the ADR 0008
  first-content decision, which this record lists as **O3**. A3 above is the
  `official_text` format, and it is approved under OA2 with the rest of A1–A6. OA3 is
  therefore read as refining O3; A3 is unchanged.
- **First content (§30.1).** For the transition budget, first content is the first
  painted frame of the destination screen, at non-zero opacity, showing either its
  skeleton or its real content. Real content painted before any skeleton passes. No
  artificial delay is added.
- **ADR 0008.** Step 2 is superseded only by an actual observation of the approved
  first-painted skeleton. If the gated runs paint real content first, the §30.1 budget
  can pass under OA3 while ADR 0008 step 2 stays open, and the evidence will say so.

### Amended gate G5 (supersedes the G5 row above)

| Gate | Passes when |
|---|---|
| G5 Performance | **Backend:** list and detail p95 ≤ 300 ms at 8 concurrent (the Phase 4 method), and the largest response measured against 512 KB. **Device**, only on **Sign-in → Articles list**, on the POCO M4 Pro (OA11) in a profile build: route push to the first painted destination frame (OA3) ≤ 400 ms over several runs, judged under OA3, with the ADR 0011 carry-over (step 2 observed while the repository takes real network time; step 1 re-measured). List → detail is not a gated device path in Phase 5. The device-gate harness is prepared and shown for **explicit approval before any measurement** is run |

The Article detail screen (A6, mobile contract) is still built and tested. Only its
device measurement is out of the Phase 5 gate.

### Scope of the `purpose.md` v3.3 update (OA12)

Only the approved Phase 5 API and content changes:

- §8.2: `pdfminer.six` for PDF text extraction in `backend/scripts/` only (OA13).
- §9.8 (new, REQ-API-013): the content read contract from "API contract" above, including
  the four `*_NOT_FOUND` codes and caching deferred to Phase 19 (OA10).
- §12: REQ-CNT-010 (the A3 `official_text` format) and REQ-CNT-011 (the A5 review ledger,
  tied to the text fingerprint and the source pages; OA16, OA17).
- §13: REQ-ING-008 (span-level, checksum-verified, deterministic extraction; the PDF stays
  git-ignored; OA14).
- §34: the four `*_NOT_FOUND` messages.
- Version 3.2 → 3.3, with a change-log row.

The OA3 first-content interpretation stays in this record. It interprets §30.1 without
changing its wording (ADR 0001).

### Owner inputs: status

| Input | Status |
|---|---|
| 1 A1–A6 | Approved (OA2) |
| 2 Licence note and use | Approved (OA15); text above |
| 3 PDF origin | Approved (OA4, OA5). `retrieved_at` stays `NULL` |
| 4 Content Reviewer | The owner (OA1). **Still needed at review time:** the email of the owner's app account in each environment where decisions are applied, so the ledger resolves to a real `reviewer_id` (REQ-CNT-009) |
| 5 `pdfminer.six` | Approved (OA13) |
| 6 No Cases, Institutions or Concepts rows | Approved (OA8) |
| 7 P5-C1, P5-C2 | P5-C2 confirmed (OA10). P5-C1 accepted with the approved contract (OA2) |
| 8 `purpose.md` v3.3 | Approved (OA12); scope above |
| 9 Device | POCO M4 Pro (OA11) |

## Results addendum: G5 (2026-10-05)

Appended under ADR 0001 (append-only): nothing above this section is edited. It
records gate G5 only; G1–G4 and G6 are recorded when Phase 5 closes. The evidence is
in `docs/evidence/phase5/README.md`, measured on `2bf7701`.

- **Device (amended G5; OA3, OA9, OA11):** POCO M4 Pro, Android 13, 90 Hz, profile
  build, Sign-in → Articles list only. 6 valid runs of 6. Route push to the first
  painted destination frame: 123.2, 44.9, 86.2, 78.3, 55.5 and 52.4 ms (median 66.9,
  worst 123.2), against ≤ 400 ms. No frame was painted blank at non-zero opacity. In
  6 of 6 runs the first painted frame showed the skeleton.
- **ADR 0011 carry-over:** met. Articles loaded through the real repository over the
  LAN development backend (the list painted 82–231 ms after the push, after 1–3
  skeleton frames), and step 1 was re-measured to first paint.
- **Backend (the Phase 4 method; owner Option B: the 30 committed, verified Part III
  records as the test content):** p95 at 8 concurrent: `GET /articles` 65.16 ms,
  `GET /articles/{id}` 39.02 ms, `?page_size=100` 59.69 ms, `?number=21A` 52.75 ms,
  all ≤ 300 ms. Largest response 8,364 bytes against 524,288; all 30 detail responses
  within 512 KB; 30 of 30 returned official texts identical to the committed text.
- **G5: passed.**
- **ADR 0008 is superseded by this record.** Its steps: (1) measured on a physical
  mid-range device in a profile build, six runs — done; (2) a skeleton in the first
  frame after the transition — observed, as the approved first-painted skeleton
  (OA3), in 6 of 6 runs; (3) the numbers recorded against ≤ 400 ms in the Phase 5
  evidence — done; (4) superseded — done here. The requirement it verified (§30.1,
  REQ-UIX-008) is unchanged.
- **This record remains Accepted.**

## Results addendum: G1–G4 and the G6 status

Appended under ADR 0001 (append-only): nothing above this section is edited. G5 is
recorded in the addendum above. The evidence is in `docs/evidence/phase5/README.md`.

### Gates

- **G1 API: passed.** Every clause has its tests, listed in the evidence. "No stack
  trace in a 500" was covered for content routes only by the app-wide crash tests;
  `test_a_crash_is_500_with_no_stack_trace` makes it explicit for the Articles list and
  detail (`75ef1ff`).
- **G2 Data: passed.** The extraction file and manifest are committed, `--verify` is
  byte-identical, all 30 numbers are present (no 731D or 132A), the grammar is valid,
  the loader is idempotent and never overwrites a verified row, and CI stages 11 and 12
  load and validate the file.
- **G3 Verification: passed.** 30 of 30 Articles approved by the named reviewer (OA1),
  each `content_review` bound to its text fingerprint (OA17); no rejections. Confirmed
  read-only against the development database on 2026-10-10. Staging and production are
  not loaded.
- **G4 Mobile: passed.** The repository swap, pagination, the detail screen's four
  states, the `notFound` action and the renderer are tested. Pending-amendment notes were
  covered only implicitly; a named Article 22 test makes them explicit (`4470f6d`). The
  coverage gates are met.
- **G5 Performance: passed** (the addendum above).
- **G6 Close: not yet met.** Done: CI is green on each pushed commit;
  `docs/evidence/phase5/` is complete; ADR 0008 is closed on the G5 physical evidence
  (`5cf8dac`); this addendum is appended. Remaining: the PR to `develop`, which follows
  this commit with the owner's approval. Phase 5 is not closed until then.

### Decisions and deviations recorded for G6

- **D-M1 (ADR 0006):** ADR 0006 expected the repository interface to survive the swap
  unchanged. Phase 5 changed it: `fetchArticles` returns an `ArticlePage` carrying the
  server's `hasNext`, and `fetchArticle(id)` was added. The existing implementers were
  updated in the same commit (`6d7b2f0`), at compile level only.
- **Accessibility fix** (`eadd72f`): the shared tappable controls announced as buttons
  but offered no tap action to assistive technology; each now gives its semantics node
  the tap. An unlabelled `AppListTile` keeps its own tap, never doubled.
- **G5 backend method:** the Phase 4 method, with the committed, verified Part III
  records as the test content (owner Option B). The timed detail workload is Article
  21A; the largest detail, Article 22, was sized but not timed.
- **Device captures:** list, detail and not-found, taken on the POCO M4 Pro. No skeleton
  still: it lasts about 1–3 frames and no delay is added to hold it (OA3); the G5 frame
  log and the tests evidence it.

### Open findings

- **An inert `AppChip` reads its label twice.** Not fixed in Phase 5.
- **Two development refresh-token sessions** of the dedicated device-test account remain
  unrevoked and unexpired, expiring on 2026-11-04 and 2026-11-09 (UTC). Their raw tokens
  are not retrievable, `POST /auth/logout` revokes only the family presented, and no
  supported account-preserving revoke-all mechanism exists, so they are left to expire
  (owner decision). The G5 evidence does not depend on them. Future device-test
  harnesses must sign out at the end of every run, including the final one, and verify
  the logout before cleanup.

### Unchanged

- P5-C1, P5-C2 and P5-C3 stay as recorded above. No content caching (OA10).
- Article detail is built and tested, but not a gated device path (OA9).
- ADR 0009's accepted limitation extends to Phase 5's new UI: no TalkBack walkthrough.
- **This record remains Accepted.**
