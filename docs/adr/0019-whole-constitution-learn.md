# ADR 0019: whole-Constitution Learn

- **Status:** Proposed. Not approved. The owner decides through the decision packet ([decision-packet-0013.md](../content-review/learn/decision-packet-0013.md)).
- **Date:** 2026-10-27 (updated 2026-10-28)
- **Phase:** 6 (Learn)
- **Decision owner:** project owner
- **Requirements:** REQ-CNT-003 (serve only verified content), REQ-CNT-010 (official text form), REQ-REV-001–006, REQ-DB-005, REQ-API-006/007, REQ-FE-009/010, REQ-AGT-003 (no AI in reading or search)

## Context

Learn served 30 reviewed Part III Articles and guided modules. The seven Part V records (52, 53, 74–78) were extracted but never reviewed (carried item A). The
goal is that a user can browse, read and understand every entry in the approved English edition.
- **Edition:** "As on 1st May, 2026", 402 PDF pages, SHA-256 `4c8e9368…1f85b` ([source-baseline.md](../content-review/learn/source-baseline.md)).
- **Inventory:** 624 entries, reconciled between the contents and the body:
  - 506 Article entries, of which 34 are printed as omitted;
  - the Preamble;
  - 26 Parts, 23 Chapters and 39 sub-headings;
  - 12 Schedules with 14 Schedule parts;
  - 3 Appendices.

## Decisions proposed

1. **Reuse the canonical Article store.**
   - An Article stays one row in `article`. Its id never changes, so progress, bookmarks and XP survive.
   - The extra facts about each Article go in a one-to-one `article_source_detail` row: place, contents and body titles, layout, indents, pages and notes.
   - Structure and the non-Article units go in `constitution_node`. Explanations go in versioned `article_explanation`.
   - Unit explanations (Preamble, Schedules, Schedule parts) go in versioned `constitution_node_explanation`.
   - This is migration 0013. It adds four tables, three `content_type` values and `structure` columns, and changes no existing row.
2. **Governance is unchanged.**
   - Loaders plan with reads and apply with inserts only.
   - Verified rows are never updated; a correction is a new version.
   - Only verified, current rows are served.
   - A test-fixture review exists only for databases whose name ends in `_test`, and its notes say it is not a content review.
3. **Text form.**
   - Official text uses the REQ-CNT-010 form: `[^n]` markers, `---`, then the printed notes.
   - The Part III renderer is reused unchanged.
   - The 30 reviewed Part III texts are reproduced byte for byte. The seven Part V records match after the correction in decision 8.
4. **Source status and review status are kept apart.**
   - `legal_status` is only what the edition prints: `omitted` or `text_printed`. It is never a claim about whether a provision is in operation.
   - `extraction_status` is `complete`, `omitted_as_published`, `needs_visual_check` or `source_defect`.
   - Review status is the row's `verification_status`.
5. **Display titles.**
   - An Article with text takes its printed body heading, without the closing stop. Where that disagrees with the contents entry, the body title is used.
   - An omitted Article takes its contents entry as printed. For example, Article 238 shows "Omitted.".
   - Both titles are stored.
6. **Source defects are kept as printed and documented in `scripts/constitution/corrections.py`.** None changes a word of the Constitution:
   - 20 markers that print no note; each gets an editorial note saying so;
   - a misprinted note label on PDF 107;
   - an unlabelled note on PDF 309;
   - two entries printed in the contents only, carrying omission evidence (Article 238, Second Schedule Part B);
   - the words missing at the PDF 211/212 break in Article 320(3): kept as printed, status `source_defect`, with two witness editions (2024 English–Malayalam diglot PDF 384; 2024 Hindi–English diglot PDF 420) and a proposed correction awaiting review. The reader shows it in a separate notice, never spliced into the text.
7. **Paragraphs follow the page.**
   - Lines continue a paragraph unless the layout shows a break: an indented first line, a clause label, a list tail back at the margin, or a gap clearly wider than the paragraph's own line spacing.
   - Pages that space list items more loosely than prose (PDF 81) no longer split each line into its own paragraph.
   - 11 units whose layout these rules cannot render (oaths, tables, salary lists) get a structured layout (decision 11).
8. **Part V metadata is corrected at extraction; nothing reviewed is overwritten.**
   - Article 74(2) is one paragraph on PDF 65; the extracted record broke it. The extractor now joins it (exact match required); `text_sha256` `b1b87774…` → `93f30143…`, words identical.
   - All seven records carry Part V, Chapter I; `source_pages.pdf` is primary and the PDF − 31 value is labelled `derived_printed`.
   - The Part V records were never reviewed, so no reviewed row changes. They reach users only after owner review.
9. **Explanations** are drafted for all 472 substantive Articles and 26 units (Preamble, Schedules, Schedule parts; long Schedules explained section by section), with these rules:
   - fixed fields: purpose, who is concerned, conditions and exceptions, connections, recap, and a hypothetical example where it helps;
   - each draft is tied to the exact text by `text_sha256`;
   - checked for case-law citations;
   - shown separately from the official text and the source notes.

   Where the edition's own notes record a later order or a court declaration (Articles 368(4)–(5) and 370), the explanation points to the printed note and does not go beyond it.
10. **Search and reading make no AI calls.**
    - Search: exact number first (21 is not 21A; "21 A", "243-I" and "371-I" are normalised), then number variants, then titles, then text, with the query treated as data.
    - Reading positions, bookmarks and text size work offline.
    - The app keeps a copy of everything served, about 2.9 MB.
11. **Structured reading layouts** for Articles 60, 69 and 159, First Schedule I and II, Second Schedule A and D, the Third, Fourth and Eighth Schedules, and Appendix I.
    - Built from character positions on the page (`scripts/constitution/layout.py`, `structure.py`): oath alternatives, table columns, group captions, totals, the header a new page repeats, list entries.
    - Refused unless its words equal the official text exactly (leader dots aside). A word placed with its row rather than where the page prints it is listed as an editorial layout note.
    - Stored beside the official text, which is unchanged; the reader offers "Reading layout" and "As extracted", both selectable.

## Alternatives considered

- **One generic content table for every unit, Articles included.** Rejected: it would move Article ids and break progress and bookmarks.
- **Updating reviewed rows in place to fix titles or layout.** Rejected: it contradicts REQ-CNT-003 and the review history.
- **Adopting the 2024 Hindi edition.** Not done: it is a different edition and its text layer is garbled. Official Hindi stays pending as an owner decision.

## Consequences

- Nothing beyond the 30 reviewed Articles reaches users until the owner reviews it. Review is the critical path.
- The demo database needs 0013 (and 0012, or a re-parenting of 0013) before the app's Constitution screens have data there.
- The three enum values stay after a downgrade, as with every earlier enum addition.

## Open owner decisions

Migrations 0012 and 0013, review of the extracted text in batches, the Part V records and
their metadata corrections, the 11 structured layouts, the Article 320 source-defect packet,
the 498 explanation drafts, and Hindi sourcing.
