# ADR 0016 — AI Teacher with user documents, Gemini, a vector store (Chroma, ADR 0017) and LangGraph

- **Status:** **Accepted (2026-10-18) for C1, C3, C5, C6, C7, C8, C9, C10, C12, C13 and D7**, recorded
  in `docs/purpose.md` v3.5. Already decided by the owner: C2 (Gemini + Chroma + LangGraph), C4 (local
  English/Hindi OCR), C11 for testing only (free tier, no billing, public or synthetic content). Not
  accepted by this ADR: public rollout or any educational content. The global daily ceilings
  (500 generations, 5,000 embedding requests, 1,000 document pages) were approved on 2026-10-19
  as application maxima (REQ-COST-004a). Migrations 0010 and 0011 were applied to the
  local demo database on 2026-10-18 under the owner's conditional authorization, after a verified
  backup and restore test. `docs/content-review/spec-v3.5-proposed.patch` is superseded.
- **Date:** 2026-10-17
- **Requirements:** REQ-PRD-002(a), REQ-TECH-001, REQ-ING-002/008/009, REQ-RAG-001–008,
  REQ-GEN-001–007, REQ-CIT-001–004, REQ-DEF-001–009, REQ-API-005/010/012, REQ-ACC-004/008,
  REQ-COST-002–007, REQ-PLAY-018–021, REQ-AIT-001–004
- **Conflict analysis:** `docs/content-review/ai-teacher-contract-proposal.md` (C1–C13)

## Specification change (accepted)

`docs/purpose.md` v3.4.1 → **v3.5**, with a change note: §2 REQ-PRD-002a; §8.2 (`pdfminer.six` also in
the user-document worker; local OCR row); §9.3 statuses for three AI codes; §9.6 document limits; §9.7
nine AI Teacher endpoints; §10.5 Scenario review columns (D7); §10.8 six tables with REQ-AIT-001–005
(OCR page state, `ocr_pages`, retention and unavailable sources); §11 two JSONB contracts; §13
REQ-ING-002 scope and REQ-ING-009; §15 output additions; §16.3 user-document citation; §34 the timeout
wording; §47 REQ-ACC-004/008 additions; §49 REQ-COST-004a.

| | SHA-256 of `docs/purpose.md` |
|---|---|
| Before (v3.4.1, ADR 0017) | `2ca37a1a7e13f653c4cf43059d8a12a97e157ce78c0770faa3fe7b3349165dab` |
| After (v3.5) | `d5a858bb627b5f153cf19c362b70b5c8d7c2ee0878e238fcd2a357a9a8add1a9` |
| v3.5 + approved ceilings (2026-10-19) | `ea4ae1b1a2155ffbfee170fb2d0d7eeb885fb97939a2f4babb748dfe78e19413` |

## Decisions

1. **Providers and versions** (checked against official docs and PyPI on 2026-10-17). Gemini through
   `google-genai` 2.28.0; generation `gemini-3.8-flash` (provisional; see 7), fast stages
   `gemini-3.5-flash-lite`; embeddings `gemini-embedding-2` at 768 dimensions (task prefixes,
   no `task_type`); Chroma (superseding Pinecone; ADR 0017), cosine, dimension 768. `langgraph`
   1.2.12 with its family pinned. Each pin is a release at least two weeks old; `langsmith`
   (a `langchain-core` dependency) stays unused — tracing is never enabled.
2. **LangGraph** orchestrates every RAG workflow, inside `app/ai/graphs/` only (CI boundary check).
   Nodes call `app/ai/client.py` (only Gemini call site) and `app/ai/retrieval.py` (only vector-store
   call site). Bounds: one widening, one schema repair, one citation retry, recursion limit 12, a
   per-call timeout and a whole-run deadline (`AI_GRAPH_DEADLINE_SECONDS`, default 45 s). The
   Scenario Engine's retrieval runs as a graph too; its decision stays the pure Rule Engine.
3. **Trust.** Retrieved ids are resolved from trusted sources only — the committed, checksummed
   authoritative corpus (`canonical-constitution_chunks.jsonl`, 33 chunks of Part III) restricted
   to Articles verified in the database now, and the caller's own `user_document_chunk` rows.
   Vector metadata is never used for text. Citations shown to users are built by the backend from
   those rows; the model returns chunk ids only.
4. **User documents** (C1, C3, C6, C7, C13). A PDF is a *user source*, labelled "Your document —
   not verified law", cited by `DocumentCitation` (filename, pages), never by `Citation`. Bytes
   are staged in Redis for one hour and never stored in PostgreSQL (the schema's no-`BYTEA` rule
   holds everywhere). The worker validates (header, ≤ 10 MB, ≤ 100 pages, encryption, parse),
   reads page by page with `pdfminer.six`, chunks within page metadata, embeds and upserts to the
   `constitutionx-user-documents` namespace with `user_id` and `document_id` on every vector, then
   writes pages and chunks. Every user-document query is filtered on the caller and re-checked in
   PostgreSQL. Deletion removes vectors first, then rows; if vectors cannot be removed, nothing is.
   Retention: 30 days, swept by the worker.
5. **Upload transport.** `POST /ai-teacher/documents?filename=` takes a streamed `application/pdf`
   body with a hard cap, rather than multipart, so no `python-multipart` dependency is added.
6. **Outcomes and codes** (REQ-API-005). Answered and clarification: 201. Insufficient evidence:
   422 `AI_INSUFFICIENT_EVIDENCE` (no model call when nothing qualifies; the refusal and only
   safe suggestions are stored in the thread, named by `Location`). Citation validation failing
   twice, or invalid JSON twice: 502 `AI_CITATION_VALIDATION_FAILED`. Timeout: 504
   `AI_UPSTREAM_TIMEOUT` ("The AI Teacher took too long to answer. Please try again.").
   Switched off, over a ceiling, provider down: 503. `AI_UNSAFE_REQUEST` stays reserved.
7. **Model choice is measured, not assumed.** The defaults favour grounded-answer quality for
   generation (3.8 Flash) and speed for short structured stages (3.5 Flash-Lite). The final
   generation model is chosen by running the eval set (§36.4) on both with the owner's key,
   comparing citation-validity rate, refusal correctness, latency and tokens.
8. **Cost guardrails (in code, provider-independent).** Kill switches `AI_TEACHER_ENABLED`, `AI_DOCUMENTS_ENABLED`,
   `SCENARIO_AI_ENABLED` (default off; on requires both keys and the index); global daily
   ceilings for generation, embeddings and document pages; per-user limits (AI Teacher 20/hour +
   200/day; documents 5/day). Tokens, thinking tokens, embedding calls and latency are logged
   per answer and stored per message.
9. **Hindi and Hinglish** (C12). The answer follows the learner's language; constitutional text is
   quoted verbatim; Article numbers are recognised in English, Devanagari and Hinglish forms.

## Defaults the owner may change

- **C4 OCR:** owner decision 2026-10-18 — local OCR (Tesseract + Poppler, English + Hindi). Pages
  OCR cannot read stay reported as unread; nothing unread is counted as processed.
- **C10 limits:** 5 uploads/day, 10 MB, 100 pages, 20 stored documents, 30-day retention.
- **C11 data use:** on Gemini's unpaid tier, Google may use prompts — including document text —
  to improve its products, and its terms require users to be 18+. Under the owner's ₹0 budget
  (2026-10-18) no billing is enabled: free-tier testing uses public or synthetic documents and
  questions only. Note: a Google Cloud budget sends **alerts**; it does not stop spending, so it is
  not a spending cap.

## Not covered

Live verification needs the owner's Gemini key, a Chroma store (local or Cloud) and a real PDF on the phone. The
account purge job (ADR 0010 C1) must call the document deletion path for vectors when it is built.
