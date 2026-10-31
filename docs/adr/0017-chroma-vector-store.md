# ADR 0017 — Chroma replaces Pinecone as the vector store

- **Status:** Accepted — explicit owner technology decision of 2026-10-18 ("Use … Chroma instead
  of Pinecone for vector retrieval … I authorize replacing the Pinecone requirement with Chroma,
  including directly necessary changes to the frozen technology list, provider-specific
  specification, ADRs, dependencies, configuration and tests").
- **Date:** 2026-10-18
- **Scope:** the vector store only. Gemini stays the LLM and embedding provider; LangGraph stays the
  orchestrator; the Rule Engine stays the Scenario Engine's decision stage. Unrelated contracts and
  every content-review requirement are unchanged. The AI Teacher contract proposal (ADR 0016,
  C1–C13) stays **proposed**; this ADR does not approve it.

## Specification change

`docs/purpose.md` v3.4 → **v3.4.1**: every Pinecone-specific clause replaced by its Chroma
equivalent (header stack, §0.4, REQ-AI-004, architecture diagram, layout comment, §8.2 vector-DB
row, §9.3 503 row, §13 pipeline, §14 flow, REQ-RAG-002, REQ-RAG-006, REQ-FE-008, REQ-OBS-005,
§39 environments and variable list, REQ-ENV-004, §43 checklist, the summary list, §49), plus a
change note; and, from the same decision ("Use … LangGraph to orchestrate every RAG workflow"),
one §8.2 row naming LangGraph as the AI workflow orchestrator.

| | SHA-256 of `docs/purpose.md` |
|---|---|
| Before (v3.4 + ADR 0015) | `063e0ed20dbdc97e8ed6c8aa8947295bc67cc5f355a3936025061beb8e276109` |
| After (v3.4.1) | `2ca37a1a7e13f653c4cf43059d8a12a97e157ce78c0770faa3fe7b3349165dab` |

## Decisions

1. **SDK:** `chromadb` 1.5.9 (latest release, May 2026). Its anonymous telemetry is switched off in
   code (`anonymized_telemetry=False`). Its default embedding function (local ONNX model) is
   **never** used: collections are created with `embedding_function=None` and every vector comes
   from the configured Gemini model.
2. **Two modes, one code path** (`app/ai/retrieval.py`, `ChromaStore`):
   - `CHROMA_MODE=local` (default): a Chroma server on this machine (`chroma run --path
     backend/data/chroma --host 127.0.0.1 --port 8001`), persistent on disk, **no Cloud account**.
     A server is used, not an in-process store, because the API and the worker are separate
     processes.
   - `CHROMA_MODE=cloud`: `chromadb.CloudClient(tenant, database, api_key)` — the three values
     come only from the private env file.
3. **Embedding space safety (REQ-RAG-002):** a collection is named
   `<prefix>-<embedding model>-<dimension>` and stamped with `embedding_model`, `embedding_dim` and
   `metric: cosine`; a collection with a different stamp or HNSW space is refused, a vector of the
   wrong dimension is never written, and readiness fails while AI is on and the stamp is wrong.
4. **Scores:** Chroma returns cosine distance; retrieval uses similarity `1 − distance`. The
   threshold is calibrated per embedding model on the eval set (`scripts/calibrate_retrieval.py`);
   the old provisional value is not carried over as calibrated.
5. **Isolation is not delegated to Chroma.** User-document queries are always filtered on the
   caller, and every returned id is re-checked against the caller's own rows in PostgreSQL before
   its text is used; vector metadata never supplies text. Deletion removes vectors by id and then by
   `document_id` filter (catching vectors a crashed run wrote), before rows.
6. **Pinecone:** no Pinecone key was ever configured, so no Pinecone index or vector was created by
   this project; nothing needs migrating or deleting. The `pinecone` pin is removed.

## Cost boundary (owner budget ₹0)

- Local mode costs nothing and needs no account.
- Chroma Cloud's Starter plan lists $5 of free credits, then usage-based pricing; its FAQ says
  exceeding limits pauses the service. That does not prove a card can never be charged, so Cloud is
  used only after the owner confirms in the dashboard that no payment method/billing is attached
  and credits remain (see the delivery plan's input list).
