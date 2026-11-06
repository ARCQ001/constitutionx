# Answer model — release candidate (owner approval 2026-10-19)

| | |
|---|---|
| Release candidate | `gemini-3.5-flash-lite` (Gemini API, free tier) |
| Fast stage (condensing, fact extraction) | `gemini-3.5-flash-lite` (unchanged) |
| Embeddings | `gemini-embedding-2`, 768 dimensions |
| Configuration | `GEMINI_MODEL` (default now `gemini-3.5-flash-lite`); changing it needs no code change |
| Boundaries | Free tier only, no billing, no paid fallback; every attempt counted against the approved daily ceilings; quota and timeout failures are honest 503/504, never retried into another model |

## Evidence (limited)

`tests/eval/model-eval-2026-10-19.json` — one run, 10 automated cases, isolated store:

| Model | Passed | Median / max latency | Notes |
|---|---|---|---|
| `gemini-3.5-flash-lite` | 10/10 | 2.8 s / 3.7 s | English ×2, Hindi, Hinglish ×2, PDF citation ×2, insufficient evidence ×2, misleading instruction in a document (flagged and ignored) |
| `gemini-3.8-flash` | 0/10 | — | one timeout, then 429 (free-tier quota); run stopped by design and not repeated |

Phone and API answers on 2026-10-19 (lite): 2.7–4.0 s on the server, 3.4–7.4 s on the phone.

**Not established by this evidence:** overall answer quality. Ten automated cases check outcomes,
citations, page references, language and injection resistance; they do not grade the prose, cover
only Part III, include no long documents, and both refusals happened at retrieval (they do not
test the model's own refusal). The retrieval threshold 0.70 remains provisional. A wider,
human-reviewed evaluation is needed before claiming answer quality.
