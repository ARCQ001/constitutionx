# AI Teacher — complete contract proposal C1–C13 (for owner decision)

Revised 2026-10-18 (twice). **Nothing here is approved**, except two owner decisions recorded
separately: Chroma replaces Pinecone (ADR 0017, spec v3.4.1) and local OCR (C4 option O2). `docs/purpose.md` is at the approved text
(v3.4.1, SHA-256 `9b540063…542e`). The proposal patch below was written against v3.4 and its
provider wording now reads Chroma; it is rebased onto v3.4.1 when approved. The exact proposed spec text is
`docs/content-review/spec-v3.5-proposed.patch` (applying it gives `df2783d3…40ab`). Code that
implements the proposal exists, uncommitted, tested only on the guarded test database; migration
0010 is **not** applied to the demo database. Each item can be approved, changed or rejected on
its own; rejecting one changes the code as stated in its "If rejected" line.

Fixed by the owner (not up for decision): Gemini as the LLM, RAG over approved app content and
user PDFs, LangGraph for every RAG workflow (Scenario Engine retrieval included, Rule Engine
kept as the decision stage), keys on the backend only, ₹0 additional spend for now.

## The thirteen items

### C1 — User PDFs are allowed, as a non-authoritative "user source"
- **Conflicts with:** REQ-PRD-002 ("not a PDF reader"); §0.4 ("user-generated authoritative content").
- **Proposed change:** add REQ-PRD-002a: the AI Teacher MAY explain and summarise a PDF the
  user uploads. It is never authoritative, never written to content tables, never cited as law,
  and is labelled "Your document — not verified law" wherever shown or cited.
- **Consequences:** answers can quote a user's notes; the app must keep two citation kinds apart
  (C8). Legal risk is contained by the label and by never validating user text as law.
- **If rejected:** the document endpoints, worker and screens are removed; AI Teacher answers
  from approved content only — which contradicts your stated requirement.

### C2 — LangGraph joins the frozen stack
- **Conflicts with:** §8 REQ-TECH-001 / REQ-AGT-011 (no dependency outside §8.2).
- **Proposed change:** §8.2 row "AI workflow orchestration: LangGraph, backend only, inside
  `app/ai/`; graph nodes call `app/ai/client.py` and `app/ai/retrieval.py` only". Pins:
  `langgraph` 1.2.12 (+ `langchain-core` 1.6.6, `langgraph-checkpoint` 4.2.0, `-prebuilt` 1.1.0,
  `-sdk` 0.4.5), `google-genai` 2.28.0, `chromadb` 1.5.9 (ADR 0017) — each ≥ 2 weeks old when chosen.
- **Consequences:** ~31 new Python packages (incl. `langsmith`, which stays unused; tracing is
  never enabled). A CI step fails if LangGraph is imported outside `app/ai/`.
- **If rejected:** contradicts your requirement; the graphs would become plain async functions.

### C3 — PDF extraction at runtime, in the worker only
- **Conflicts with:** REQ-ING-008 / §8.2 (`pdfminer.six` "in `backend/scripts/` only"); REQ-ING-002
  ("ingestion lives in `backend/scripts/`").
- **Proposed change:** scope both to authoritative/derived content; add REQ-ING-009: user documents
  are processed only by `app/workers/user_documents/` (same `pdfminer.six` version). CI checks the
  boundary.
- **Consequences:** `pdfminer.six` becomes a runtime dependency of the worker. No new library.
- **If rejected:** user PDFs cannot be processed (no other sanctioned runtime extractor).

### C4 — Scanned PDFs (open decision; OCR is not silently dropped)
- **Gap:** §8.2 has no OCR engine. Three options:

| | O1 Honest report (now) | O2 Local OCR (Tesseract) | O3 Provider OCR (Gemini) |
|---|---|---|---|
| Text PDF | Fully read | Fully read | Fully read |
| Scanned PDF | **`failed`**: "No readable text was found. Scanned pages are images…" | Read by OCR (English + Hindi models), lower accuracy than text | Read by the model |
| Mixed PDF | `ready`, shown as **"Partly read"** with the scanned pages listed; any answer drawing on it says those pages were not read | All pages read; OCR pages marked as OCR | All pages read |
| Leaves the backend | — | Nothing (runs locally) | Page images |
| Cost | ₹0 | ₹0 (local CPU) | ₹0 on the free tier, but Google may use the images |
| Needs | — | Tesseract + a PDF rasteriser (Poppler) installed in the worker; §8.2 row | Spec change; private PDFs unacceptable on free tier |

- **Owner decision (2026-10-18): O2, local OCR.** Implemented: Tesseract 5.4 (English + Hindi
  models) and Poppler on this machine; an image page read by OCR is marked `ocr`, one it cannot
  read stays `scanned` (reported, not processed); page numbers are kept. Tested with a real
  synthetic scanned page.
- **Never:** an unread scanned page counted as processed. Today an all-scanned PDF ends `failed`.

### C5 — Endpoints
- **Conflicts with:** §9.7 REQ-API-012 (only `POST /ai-teacher/messages`, `GET /ai-teacher/threads/{id}`).
- **Proposed change:** add `GET /ai-teacher/threads`, `DELETE /ai-teacher/threads/{id}`,
  `POST /ai-teacher/documents?filename=` (streamed `application/pdf` body, size-capped — chosen
  instead of multipart to avoid a `python-multipart` dependency), `GET /ai-teacher/documents`,
  `GET /ai-teacher/documents/{id}`, `DELETE /ai-teacher/documents/{id}`,
  `POST /ai-teacher/messages/{id}/report` (REQ-PLAY-018 has no endpoint today).
- **Consequences:** 7 more routes; the route-allowlist test lists all 9.

### C6 — Tables (migration 0010)
- **Conflicts with:** §10 (no thread/message tables although `GET /threads/{id}` exists; no document or report tables).
- **Proposed change:** §10.8: `ai_thread`, `ai_message` (outcome, served answer, prompt version,
  retrieved chunk ids, tokens, latency), `user_document` (status, failure reason, page counts,
  `retain_until`, UNIQUE (user, sha256)), `user_document_page` (text / scanned / empty),
  `user_document_chunk`, `ai_report`. All cascade from `user`. **No PDF bytes in PostgreSQL**
  (REQ-VID-002's no-BYTEA rule holds): bytes are staged in Redis for ≤ 1 hour, then deleted.
- **Consequences:** 6 tables, 4 enum types, 3 JSONB columns; downgrade deletes all AI Teacher rows.
- **Status:** passes the migration cycle and schema contract on the test DB; **not applied to the
  demo DB** (your 0009 authorization does not cover it).

### C7 — Separate vector collection for user documents
- **Conflicts with:** REQ-ING-006/007 (one authoritative namespace; fixed chunk metadata).
- **Proposed change:** Chroma collection `constitutionx-user-documents-<model>-<dim>`, metadata
  `{user_id, document_id, page_from, page_to, source_kind}` (no text, no filename). Every query is
  filtered on the caller; every returned id is re-checked against the caller's own rows in
  PostgreSQL; text always comes from PostgreSQL, never from vector metadata.
- **Consequences:** a mis-filtered or tampered index cannot leak another user's text (tested).

### C8 — A second citation kind
- **Conflicts with:** §16.1/§16.2 step 3 (every citation resolves to `content_source`); §15 schema
  (no clarification state).
- **Proposed change:** §16.3 `DocumentCitation {citation_id, source_kind:"user_document",
  document_id, filename, chunk_id, page_from, page_to}`, kept apart from `Citation`. Steps 1–2 for
  every claim; steps 3–7 for authoritative claims; an Article named only by a user document is
  shown as what the document says, never validated as law. §15 output gains
  `document_citations`, `needs_clarification`, `clarifying_question`, `language`.
- **Consequences:** the app shows law and the user's notes in separate, labelled source lists.

### C9 — Account purge and export cover AI data
- **Conflicts with:** REQ-ACC-004 / REQ-ACC-008 (AI data not listed).
- **Proposed change:** purge removes threads, messages, reports, documents, pages, chunks, staged
  bytes **and their vectors**; export includes threads, messages and document metadata (not PDF
  text). Database rows already cascade (tested: 17 user-keyed tables emptied).
- **Consequences:** the purge job (still unbuilt, ADR 0010 C1) must delete vectors first.

### C10 — Limits for documents
- **Gap:** §9.6 / REQ-COST-003/004 have no document limits, global ceilings or kill switches.
- **Proposed change:** per user: 5 uploads/day, ≤ 10 MB and ≤ 100 pages each, ≤ 20 stored. Global
  daily ceilings (configurable): 500 generations, 5,000 embedding calls, 1,000 document pages.
  Kill switches `AI_TEACHER_ENABLED`, `AI_DOCUMENTS_ENABLED`, `SCENARIO_AI_ENABLED` (default
  **off**; on requires keys and index). AI Teacher keeps §9.6's 20/hour + 200/day.
- **Consequences:** a large textbook (> 100 pages / 10 MB) is refused with that reason; a busy day
  can hit the global ceiling, after which AI answers say the service is unavailable (honest 503)
  while every other module works. These limits are enforced by our code and do not depend on any
  provider billing feature. The free-tier provider limits (shown only in AI Studio) may be lower.
- **If you want different numbers:** they are configuration, no code change.

### C11 — Provider data use
- **Fact (Gemini API terms, checked 2026-10-17):** on unpaid services Google may use submitted
  content and responses to improve its products, with possible human review; users must be 18+;
  paid services are not used for improvement. A Google Cloud budget sends alerts only — it is
  **not** a spending cap.
- **Proposed handling under ₹0:** no billing. Free-tier testing with public or synthetic documents
  and questions only; no private or other users' PDFs until you decide otherwise. The documents
  screen shows this notice.

### C12 — Languages
- **Gap:** no language contract.
- **Proposed change:** answer in the learner's language (English, Hindi in Devanagari, or
  Hinglish); constitutional text quoted verbatim in the source's language (the corpus is the
  English text); Article numbers recognised as "Article 21", "Art. 21A", "अनुच्छेद २१", "anuchhed 21"
  (Devanagari digits normalised) for filtering and validation.
- **Consequences:** a Hindi answer explains in Hindi but its quotes and citations point to the
  English text; Hindi quality depends on the model and is checked in the eval set. Free-text
  outside these forms (e.g. "इक्कीसवां अनुच्छेद") is not recognised as an Article number, so no
  Article filter is applied — retrieval still runs.

### C13 — Retention
- **Gap:** no retention rule for user documents or conversations.
- **Proposed change:** PDF bytes: deleted as soon as processing ends (≤ 1 hour staging in Redis).
  Extracted text, chunks and vectors: until the user deletes the document or 30 days after upload,
  then deleted by the worker's sweep (vectors first). Threads: until the user deletes them or the
  account is purged. Reports: with the message they report.
- **Consequences:** a user must re-upload after 30 days; deleted documents stop grounding answers
  immediately; if the vector store is unreachable, deletion fails as a whole (503) rather than
  leaving searchable vectors behind.

## What content leaves the backend (when AI is switched on)

| To | What | Never |
|---|---|---|
| Gemini — generation | The question; up to 6 earlier turns of the thread (question + served answer text); the retrieved chunk texts (Constitution text and, if chosen, user-document text) labelled by Article/page or "your document, pp. x–y" | Filenames, user ids, emails, tokens |
| Gemini — follow-up condensing | The latest question and up to 6 earlier turns | Document text |
| Gemini — embeddings | The question text; each user-document chunk's text (title "none") | Filenames |
| Chroma (local server or Cloud) | Vectors with metadata `user_id` (a random UUID), `document_id`, page numbers, `source_kind`; for the Constitution, Article/page metadata | Any text, filenames, emails |
| Logs | Outcome, latency, token and call counts | Question, answer or document text |

## Decisions requested
Approve, change or reject each of C1–C13; choose O1/O2/O3 for C4; say whether migration 0010 may
be applied to the demo DB (separately from 0009).
