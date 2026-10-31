# Owner decisions (20, 28 and 31 Oct 2026)

You decide in chat; I record your exact decision through the established tooling (`scripts/record_owner_decision.py`), against full fingerprints resolved from the local validators. The review batch (`packets/review-batch-2026-10-19.html`, revision 2) gives the reply for each.

## Decided by you on 20 Oct 2026

- PDF page numbers are the primary references; "PDF page − 31" may appear only as a labelled derived reference, never as a printed page.
- Grouping-only presentation is accepted as a product choice. It does not replace the substantive lesson or certify source verification.
- The downloaded procedural documents are for research and draft preparation. Editions are recorded and currency is unconfirmed.

## Decided by you on 28 Oct 2026 (your words, quoted from the chat)

- **D1, migrations 0012 and 0013 on the demo database.** "I authorize applying migrations 0012 and 0013 to constitutionx_demo using the reviewed migration packet." Applied on 28 Oct with the packet's procedure:
  - backup `constitutionx_demo_pre0012_0013_20261028.dump`, SHA-256 `9cfbd352578ab97e57f705596827c7469f77eb9a95205bce777df36d91d54b7e`, restored into the test database with all 46 table fingerprints identical;
  - the upgrade rehearsed on that restored copy first;
  - after the upgrade, all 46 existing table fingerprints were unchanged.
  This closes **J**.
- **D2, Article 320(3).** "Keep Article 320 exactly as printed, with the separate source-defect notice and witness references. Do not silently insert the missing wording." The record's gap status is now `kept_as_printed`; `text_sha256` `7d773622…` is unchanged.
- **D8, Hindi.** "Continue with the approved English edition. Keep official Hindi pending and clearly labelled; do not mix editions."
- Loading new content as drafts: "This permission is not content approval." Nothing has been approved by the loading.

## Decided by you on 31 Oct 2026 (your words, quoted from the chat)

- **Learn, P02–P39 and the 11 layouts.** Acceptance basis: "Acceptance based on the supplied review packets and assisted source comparison." You approved "P02–P39: 587 outstanding text decisions; P02–P39: 493 outstanding explanation decisions; the 11 structured reading layouts, including their disclosed editorial relocations", bound to `manifest.json` `2035c0525deae0a83421975e2ff77070bf738c5e6284549a2e482d00d2552714`. Not recorded: personal page-by-page inspection or professional legal certification.
  - Recorded through `record_owner_decision.py`: 1,091 lines (587 text, 493 explanation, 11 layout). Every record's fingerprint matched the manifest, so none was held.
  - P01 and the Part III approvals are unchanged. Article 320 stays as printed with its separate notice. English only.
  - Applied to `constitutionx_demo`: 1,091 decisions, 0 problems. Appendix I's stored draft predated its extraction correction, so it was superseded (`--supersede-changed-drafts`) before the apply.
  - Served, checked through the API: 624 of 624 entries in printed order; 498 explanations, exactly the approved set; the 11 layouts; offline-pack texts hash-identical to the extraction.
- **Engine content.** "On the same supplied-packet and assisted-comparison basis, I accept the listed educational content and its stated checks for neutral facts, constitutional role attribution, clause-consistent outcomes, citations and educational framing." Approved: D `c54a28e5…`, R `92d4717a…`, G `81effc12…` and `e79270d5…`, S `a7e3539f…`, and P `cae64fcf…`, "the unchanged 18-item PM profile … bound to the corrected Article 74 source". "Substantive changes are not covered."
  - Each fingerprint was recomputed by the recorder and matched your prefix before anything was recorded.
  - D and R applied: two Scenario Engine situations are served.
  - G applied. The demo still held two older seed drafts with the same titles and versions (never reviewed, never played). They were kept, relabelled `1-superseded-<id>`, and superseded by the approved versions (`role_play_content load --supersede-changed-drafts`, new). Backup first: `demo_pre_roleplay.dump`, SHA-256 `a3df54990cf1085e51e1dd48f7448eeab1c8b865f9e53ea723d750d936a78709`.
  - S applied, with the P profile gate passing. Served: three Role Play scenarios and three roles.
  - R's link to the Prime Minister Role Play (ADR 0018) was inserted by the new `scenario_content link` command.
  - Written decisions were switched on for the local demo only (`ROLE_PLAY_CUSTOM_DECISIONS_ENABLED=true` in `.env.demo`) for the flow check you asked for.
- **M, migration 0014 on `constitutionx_demo`.** "This approves the migration, not unfinished Amendment Act content." Applied by explicit revision (no `upgrade head`, no downgrade):
  - fresh backup, SHA-256 `24798e69ed9879536bc9bef9714d29ae4526295aa9c2ed23a2324a4e9219f7d4`;
  - schema identical to the rehearsal (`48d84ff5…`); migration file identical (`371203c9…`);
  - the 50 existing tables identical (1,942 rows); the 3 new tables empty; 2 enum values added.
  - No Act is loaded or served.

## Pending content decisions (each separate)

- [x] **A.** Part V Articles 52, 53, 74–78 (31 Oct, in the Learn batch)
- [x] **P.** Prime Minister profile, now `cae64fcf…` after the Article 74 line rejoin (31 Oct)
- [x] **S.** Prime Minister situations, revision 3, `a7e3539f…` (31 Oct)
- [x] **R.** Prime Minister rules, revision 3, `92d4717a…` (31 Oct)
- [ ] **Q1 / Q2.** demo-quiz-3 questions `1b3fa75c…` and `df58c99f…`
- [x] **D.** Article 22 scenario `c54a28e5…` (31 Oct)
- [ ] **E.** Lesson revision 3 `0e6d9a97…`
- [ ] **F.** Grouping record, module 3, revision 4
- [x] **G.** Role Play arrest `81effc12…` and well `e79270d5…` (31 Oct)
- [ ] **Amendment Acts.** `amendment-acts-batch-2026-10-31.md`: 98 Acts ready for a decision, 8 held (OCR not yet compared with the page images). Recording needs an Acts review ledger, not built yet.

## Pending other decisions

- [x] **M.** Migration 0014 on the demo database (31 Oct)
- [x] **J.** Migration 0012 on the demo database (D1, 28 Oct)
- [ ] **K.** Keystore backup confirmation
- [ ] **L.** Paid hosting
