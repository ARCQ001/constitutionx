# AI data flow — what leaves the backend and what Chroma stores

Written 2026-10-18 from the code (`app/ai/`, `app/services/`, `app/workers/`). Applies when an AI
switch is on. **Local Chroma keeps only the vector store on this machine; embeddings and answers
still come from Gemini over the internet. The AI workflow is not offline.**

## 1. Ingestion — text sent to Gemini to be embedded

| Content | Sent to Gemini (`embed_content`, model `gemini-embedding-2`, 768 dims) | Not sent |
|---|---|---|
| Part III corpus (public) | Each chunk's text, with the title "Article N. <title>" | — |
| A user's PDF | Each chunk's extracted text (from the text layer or local OCR), title `none` | Filename, user id, email, PDF bytes, page images |

Local OCR (Tesseract + Poppler) runs on this machine: page images never leave the backend.

## 2. Retrieval — text sent to Gemini to embed the query

| When | Sent | Not sent |
|---|---|---|
| Every question | The question text (or, for a follow-up, the standalone question the condensing step wrote), prefixed `task: search result \| query:` | User id, history, documents |
| Scenario Engine | The person's situation text (already sent for fact extraction) | — |

The search itself runs in Chroma (local), filtered by Article, user and document.

## 3. Answering — text sent to Gemini for generation

| Step | Sent (`generate_content`) | Not sent |
|---|---|---|
| Follow-up condensing (fast model) | The latest question and up to 6 earlier turns (questions and served answer text) | Document text |
| AI Teacher answer | Fixed instructions; the retrieved excerpts (Constitution text labelled by Article and page; user-document text labelled "your document, pp. x–y"); up to 6 earlier turns; the question | Filenames, user ids, emails, tokens, unretrieved text |
| Scenario extraction (fast model) | The situation text and the list of fact keys | — |
| Scenario explanation | Retrieved excerpts, the options with statuses already fixed by the Rule Engine, the situation summary | — |

Answers come back as JSON. Citations are built by the backend from its own records, not from
model text.

## 4. Chroma — what is stored

| Collection | Per vector | Never stored |
|---|---|---|
| `constitutionx-authoritative-gemini-embedding-2-768` | id (chunk id), 768 numbers, metadata: `chunk_id`, `document`, `source_id`, `source_type`, `authority`, `version`, `effective_date`, `part`, `article`, `page`, `structural_path`, `token_count` | Text |
| `constitutionx-user-documents-gemini-embedding-2-768` | id (chunk id), 768 numbers, metadata: `user_id` (random UUID), `document_id`, `page_from`, `page_to`, `source_kind` | Text, filename, email |

Collection stamp: `embedding_model`, `embedding_dim`, `metric: cosine`. Text always comes from
PostgreSQL or the committed corpus, after an ownership check.

## Testing boundaries

- Free-tier tests use public (Constitution) or synthetic text only; no private or other users' PDFs.
- On Gemini's unpaid tier, Google may use prompts and responses to improve its products (Gemini
  API terms). Billing status cannot be read from the key; it is confirmed in AI Studio.
- Hash vectors used by automated tests live only in temporary stores and in collections stamped
  `test-word-hash`; the live check uses its own store (`data/chroma-live-eval`, `eval-` collections).
