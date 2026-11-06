# Learn: the source baseline (25 Oct 2026)

Learn uses one edition of the Constitution. Nothing from another edition is mixed in or silently swapped for it.

## The adopted edition

| Field | Value |
|---|---|
| Publisher | Government of India, Ministry of Law and Justice, Legislative Department |
| Title | The Constitution of India [As on 1st May, 2026] 2026 |
| Language | English. The title page is bilingual (Hindi and English); the text is English only. |
| As on | 1 May 2026 |
| File | `constitution_of_india.pdf`: 402 PDF pages, PDF 1.7, modified `D:20260612045743Z` |
| SHA-256 | `4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b` |
| Approved | Owner, 2 Oct 2026 (ADR 0012). Every extraction tool refuses any other file (`scripts/part_iii/pdf.py: verify_source`). |
| Kept at | `backend/data/source_documents/` (not committed) |
| Publication page | https://www.legislative.gov.in/constitution-of-india/ |

## Compared with what the publisher serves today

Copies were retrieved from the Legislative Department on **25 Oct 2026, 06:37 UTC**. They are kept outside git, in the session scratchpad.

| What was retrieved | URL | SHA-256 | Pages | Result |
|---|---|---|---|---|
| English, As on 1 May 2026 | https://www.legislative.gov.in/static/uploads/2025/07/88cca69e868e50b217f855be2fb8bdba.pdf | `de49fa4d3ca5c01c394c8b62ced37c6ec866c32d938998966ed900806062fa2d` | 402 | **Same edition**, an earlier upload (modified `D:20260610092721Z`) |
| Gujarati translation, 2026 (Official Languages Wing) | https://www.legislative.gov.in/static/uploads/2025/07/316140f5938919bbbce4c22f1bf3d5ff.pdf | `f088076b333467136fa900f0d99dc432ffb52d6bdcc42f55d1cd4bb7b828a2c9` | 411 | Not English. Not used. |
| Santhali translation, 2025 (Official Languages Wing) | https://www.legislative.gov.in/static/uploads/2025/12/aa187bd277347972681116b208a267e2.pdf | `34f9537ee5dfce3d754b449886a051e61b49d2473eeef3098bdd9825dade4d10` | 409 | Not English. Not used. |

The approved file and the served `de49fa4d…` file were compared page by page, by text. Their text differs on **one page only**: PDF page 223, Article 332A(3).

- The served file reads "As nearly as may be **,** one-third" and "the **Sceduled** Tribes".
- The approved file reads "As nearly as may be, one-third" and "the Scheduled Tribes".

The approved file is the later, corrected upload of the same edition, so the baseline stays as approved. If the publisher's file changes again, re-run the comparison (`compare_editions.py`, a read-only scratchpad tool) before any re-extraction.

## Pages

- All pages are **PDF pages**. The contents are on PDF 4–31, and the body starts at PDF 32 (the Preamble).
- The PDF prints a page number on **35 pages only**. These are listed in `printed_page_numbers` in the inventory, found by `scripts/constitution/pages.py` and confirmed independently with PyMuPDF.
- On all 35 pages, the printed number equals PDF page − 31. Owner decision, 20 Oct 2026: PDF − 31 may appear only as a *labelled derived reference*, never as a printed page.

## Hindi

**Official Hindi coverage: 0%, pending.** English development is not blocked by this.

### Rechecked 25 Oct 2026: the "(2026) (Diglot-Hindi and English)" listing

The site search returns post 18328, titled "The Constitution of India (2026) (Diglot-Hindi and English)".

- **Record:** `https://www.legislative.gov.in/cms/wp-json/wp/v2/central_documents/18328`. Created 2025-08-13, modified 2026-06-17, `file_date` 20260617.
- **Slug:** `the-constitution-of-india-2024-diglot-hindi-and-english-coi_2024`.
- **Attachments:** media 18329 (`pdf`) and 24066 (`pdf_both`). Both were downloaded at 2026-10-25T07:24Z.

| Attachment | URL | SHA-256 | Pages | PDF dates |
|---|---|---|---|---|
| 18329 | https://www.legislative.gov.in/static/uploads/2025/08/cb1b190ea633a1746368ed1fac35fb30.pdf | `fe8d68a980c1a28e3ff53331b67c6e915c0f1d3f355d05ec6eeeb2a4f5abf82a` | 803 | created 2024-05-09, modified 2024-06-10 |
| 24066 | https://www.legislative.gov.in/static/uploads/2025/08/575648bd8ecb7654db902b93115d35e4.pdf | `f1dd6521f4126323a2d50ae6079c0dada5fb4dcae96b5d15786dde9f989ceea2` | 803 | created and modified 2026-06-17 |

What the files are:

- **Attachment 18329 is the 2024 edition.** Its cover reads "As on 1st May, 2024". Its preface describes the sixth pocket diglot edition, with amendments up to the Constitution (One Hundred and Sixth Amendment) Act, 2023.
- **Attachment 24066 is the same document, patched.** Its text differs from 18329 on 11 pages only:
  - the cover and preface (PDF 1–3): the cover *image* now reads "[As on 1st May, 2026]", but the 2024 wording is still in the text layer beneath it;
  - footnotes on PDF 286–287, 440–441 and 444–447: "(w.e.f. 16-4-2026)" and "16-4-2026" are overlaid on the 106th Amendment notes. The superseded "(date yet to be notified)" / "(अधिसूचना की तारीख से)" text remains in the text layer.
- **Notes check:** the English baseline's notes give the same commencement date, "(w.e.f. 16-4-2026)", on PDF 144, 221, 223 and 224. So the patched notes agree with the baseline.
- **Language:** the substantive pages alternate Hindi and English (for example, PDF 101 is Hindi and PDF 402 is English).
- **Extraction quality, Hindi:** not usable as verbatim text. The text layer is systematically mis-encoded by a legacy font mapping: "संͪ वधान" for संविधान, "अͬ धकार" for अधिकार, "ɉ"/"Ʌ" for vowel signs. The patched pages also carry overlapping old and new text.
- **Correspondence:** not established article by article. It would need a correct Hindi text: either a verified repair of the encoding, or reading from the page images.

**Conclusion:**

- The listing's "(2026)" label is a patched reprint of the 2024 diglot. It is not a verified 2026 Hindi text.
- No official Hindi text is shown.
- The 2024 Hindi edition is not adopted as equivalent.
- **Owner decision:** whether to fund the verification work, i.e. a deterministic glyph-repair table checked against page images, page by page, with review. Hindi or Hinglish *explanations*, labelled as explanations, are a separate matter under the normal review process.

## The inventory

`backend/data/processed/constitution_inventory.json` (manifest key `constitution_inventory`) is built by `python -m scripts.constitution.inventory --pdf <approved PDF>`. `--check` rebuilds it and compares; it writes nothing.

It lists, in printed order, the Preamble, every Part, Chapter, sub-heading and Article (suffixed ones included), and every Schedule, Schedule part and Appendix. Each entry carries:

- a stable `key`;
- its contents page and body pages;
- any printed page numbers within its span;
- `legal_status`.

Every count is derived from the entries. Reconciliation between the contents and the body, as built on 25 Oct 2026:

- **Every Article** in the contents is found at its body heading, in order. No body heading is missing from the contents.
- **Omissions:** the contents and the body agree on every omitted Article. The body prints each as "[Title.].—Omitted by …".
- **Not found in the body**, because both are omitted with no body heading:
  - Article 238 (inside the omitted Part VII);
  - Second Schedule, Part B.
- **Located by title**, because the body prints no label for them:
  - Part VII (PDF 142) and Part VIII (PDF 143): the body prints only their titles;
  - the Second Schedule (PDF 294): it opens with "[Articles 59(3) …]" and "PART A";
  - Appendix II (PDF 401).

  Page images were inspected for each of these.
- **Titles that differ between the contents and the body.** These are recorded, not corrected:
  - Article 232: the contents print a substitution note; the body prints "Interpretation.—Articles 230, 231 and 232 subs. by …";
  - Article 268A: "collected by" in the contents, "collected and appropriated by" in the body;
  - Article 371J: "the State of Karnataka" in the contents, "State of Karnataka" in the body.
- **Printed forms normalised to one identifier:**
  - "243-I.", "243-O." and "371-I." (a hyphen, so the I or O is not read as a numeral);
  - "243 ZI." (a space);
  - "371B ." (a space before the stop).

`legal_status` records only what the edition prints:

- `omitted`;
- `text_printed`, which is not a claim that a provision is currently in operation.

Review status is kept elsewhere, in the review ledgers and the reconciliation report.
