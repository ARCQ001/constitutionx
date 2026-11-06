# Prime Minister sources: retrieval and draft extraction (19 Oct 2026)

On 19 Oct 2026 the owner authorised retrieval and draft extraction. That authorisation does **not** cover verification or publication. Nothing here is reviewed, verified, served or part of the verified corpus.

## Constitution of India (the approved PDF, `4c8e9368…f85b`)

The PDF prints no page numbers. Pages below are **PDF pages**; any "reference page" in a record is derived as PDF page − 31.

| Item | Status | Where |
|---|---|---|
| Articles 52, 53, 74–78 | extracted; review candidate (Part V, Chapter I) | `backend/data/processed/part_v_executive_articles.jsonl` |
| Articles 54–59, 61–68, 111–117, 352, 356, 360 (24) | **draft extraction**: same pipeline, footnotes matched; an independent engine (PyMuPDF) found every word of all 24 in order | `backend/data/processed/pm_sources_draft.jsonl`, manifest `pm_sources_draft` |
| Article 60 (PDF 59–60), Article 69 (PDF 62) | **isolated for visual verification**: the oath's alternatives are printed stacked; there is no faithful text rule. They block nothing else. | manifest `pm_sources_draft.isolated` |
| Articles 70–73 (PDF 63–64) | **isolated**: the heading of Article 71 begins with a substitution footnote marker the segmenter does not recognise | same |
| Articles 85–88 (PDF 71–72) | **isolated**: the heading of Article 85 begins with a footnote marker | same |
| Article 123 (PDF 87–88) | **isolated**: a note continues from the previous page | same |
| Second Schedule (PDF 285–299), Third Schedule (PDF 300–303), Tenth Schedule (PDF 376–379) | **isolated**: Schedules (salaries, oath forms, paragraphs), not Articles; to be compared with the page images | same |

Re-running `python -m scripts.part_v.draft_sources --pdf <approved PDF>` reproduces the draft file. The reviewed Part III and Part V files are byte-identical to before (their `--verify` passes).

## Procedural rules (official publishers)

These are kept outside git in `backend/data/source_documents/official/`.

| Document | Publisher and URL | Retrieved (UTC) | SHA-256 | Pages | Edition |
|---|---|---|---|---|---|
| The Government of India (Transaction of Business) Rules, 1961 | Cabinet Secretariat, https://cabsec.gov.in/writereaddata/transactionofbusinessrulescomplete/completeaobrules/english/1_Upload_3983.pdf | 2026-10-19T15:53Z | `f7d045de0ed9f1eb9eb27f8645ffeda2fa534f03ea3f88de62030d8919315324` | 31 | as amended up to Amendment Series no. 75, 13 Jan 2025 |
| The Government of India (Allocation of Business) Rules, 1961 | Cabinet Secretariat, https://cabsec.gov.in/writereaddata/allocationbusinessrule/completeaobrules/english/1_Upload_4265.pdf | 2026-10-19T15:53Z | `0f267f75987251a90ddc415b7bbabae929206bd3d0e3f5972e9bf902628b3a07` | 203 | as amended up to Amendment Series no. 386, 22 Jul 2026 |
| Rules of Procedure and Conduct of Business in Lok Sabha | Lok Sabha Secretariat, https://sansad.in/uploads/LSPP_Questions_Procedure_rules_2c7312313c.pdf | 2026-10-19T15:54Z | `779499576273f7846c47bbdc5d8d10caaf217dd93f66cd70318b71326618640e` | 265 | Sixteenth Edition, 2019 (whether a later edition exists is **not verified**) |

**Owner decision, 20 Oct 2026:** use these documents for research and draft preparation. They are **not** presented as confirmed current law. Unresolved currency checks:

- whether the Transaction of Business Rules have amendments after series no. 75 (13 Jan 2025);
- whether the Allocation of Business Rules have amendments after series no. 386 (22 Jul 2026);
- whether a Lok Sabha Rules edition after the 16th (2019) exists.

Rules drafted from them will cite them by document, edition and page, and serving any such rule needs your separate review.

## Next steps (unfinished, scheduled)

1. The owner looks at the isolated passages' page images. A faithful text rule for stacked oath alternatives and for marker-led headings is drafted for review.
2. Draft extraction of the relevant rules from the three procedural documents for research and drafting (authorised 20 Oct); currency checks first.
3. Prime Minister situations and rules for dissolution (Article 85), ordinances (Article 123), emergency (Article 352, including the written Cabinet decision in 352(3)), President's rule (Article 356) and financial matters (Articles 112–117), each reviewed before it is served.
