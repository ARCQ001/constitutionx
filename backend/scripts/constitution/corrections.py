"""Source defects the extractor handles explicitly, each with its evidence (Learn, 2026-10).

Nothing here changes a word of the Constitution. These entries fix how printed *notes* are
paired with their markers where the published PDF misprints a label or omits a note. Each was
found by the extractor, confirmed by a second engine (PyMuPDF) and checked on the page image
(25 Oct 2026). They are review material like everything else.
"""

from __future__ import annotations

#: (PDF page, n-th note start on the page, counting from 0) → the label it stands for.
#: PDF 107 prints its four notes as "2.", "2.", "3.", "4." against markers 1–4: the first "2."
#: is note 1 by position (page image checked).
NOTE_LABEL_CORRECTIONS: dict[tuple[int, int], str] = {(107, 0): "1"}

#: (PDF page, how the line opens) → the label of the note that line starts.
#: PDF 309 prints note 2, "The words "or Rajpramukh" omitted by s. 29 and Sch., ibid. …", with
#: no label, directly under note 1 (page image checked).
UNLABELLED_NOTES: dict[tuple[int, str], str] = {
    (309, 'The words "or Rajpramukh" omitted by s. 29'): "2"
}

#: The note written for a marker whose page prints no note with its label. It is editorial,
#: marked as such, and the reader shows it apart from the official notes.
ORPHAN_NOTE = "[Editorial: the source prints this marker but no note for it on PDF page {page}.]"

#: Every (PDF page, label) whose marker has no printed note, confirmed by both engines and on
#: the page image. The extractor reports orphans; a test requires the report to equal this set,
#: so a new orphan can never pass silently.
CONFIRMED_ORPHANS = frozenset(
    {
        (178, "1"),
        (179, "1"),
        (208, "1"),
        (209, "3"),
        (210, "1"),
        (212, "2"),
        (213, "2"),
        (310, "1"),
        (313, "1"),
        (314, "1"),
        (344, "1"),
        (345, "1"),
        (349, "2"),
        (350, "2"),
        (352, "1"),
        (353, "1"),
        (369, "1"),
        (370, "1"),
        (373, "1"),
        (374, "1"),
    }
)

#: Omitted entries the body prints no text for, and where the source records their omission:
#: (the unit carrying the note, text the note must contain). The extractor copies the note into
#: the entry's record and refuses to run if it is not found.
OMISSION_EVIDENCE: dict[str, tuple[str, str]] = {
    # [238. Omitted.] in the contents (PDF 17); the body prints Part VII's title alone on
    # PDF 142, with the note "Omitted by the Constitution (Seventh Amendment) Act, 1956 …".
    "article:238": ("part:VII", "Omitted by the Constitution (Seventh Amendment) Act, 1956"),
    # "PART B.—[Omitted.]" in the contents (PDF 30); the Second Schedule's notes on PDF 294.
    "schedule_part:second/PART_B": ("schedule_part:second/PART_A", "Part B omitted"),
}


#: Words the approved edition omits at a page break, with the official publications that print
#: them. The official text stays exactly as printed; the reader shows this separately, labelled
#: as a proposed correction awaiting the owner's review. Evidence checked 28 Oct 2026: the page
#: image of PDF 211-212 (the line is absent from the page, not only from the text layer); the
#: earlier upload of the same 2026 edition (de49fa4d..., also absent); no Amendment Act after the
#: 106th (2023) is cited anywhere in the edition's notes, and both witnesses include the 106th.
SOURCE_GAPS: dict[str, list[dict[str, object]]] = {
    "article:320": [
        {
            "pdf_pages": [211, 212],
            "printed_before": "(3) The Union Public Service Commission or the State Public Service",
            "printed_after": "(a) on all matters relating to methods of recruitment to civil "
            "services and for civil posts;",
            "witnesses": [
                {
                    "publication": "The Constitution of India (Second Diglot Edition, "
                    "English-Malayalam), Government of India, Ministry of Law and Justice",
                    "edition": "2024, inclusive of the Constitution (One Hundred and Sixth "
                    "Amendment) Act, 2023",
                    "sha256": "d001a5b4a1546f6dcf4c6f9c136b63504289627b4e560046fdbc10ee5e59d4d5",
                    "pdf_page": 384,
                    "url": "https://www.legislative.gov.in/static/uploads/2025/08/"
                    "7af1daa22d65f9d04c00ae9b9aa5a799.pdf",
                    "text": "Commission, as the case may be, shall be consulted\u2014",
                },
                {
                    "publication": "The Constitution of India (Diglot Edition, Hindi-English), "
                    "Government of India, Ministry of Law and Justice",
                    "edition": "2024",
                    "sha256": "fe8d68a980c1a28e3ff53331b67c6e915c0f1d3f355d05ec6eeeb2a4f5abf82a",
                    "pdf_page": 420,
                    "url": "https://www.legislative.gov.in/static/uploads/2025/08/"
                    "cb1b190ea633a1746368ed1fac35fb30.pdf",
                    "text": "Commission, as the case may be, shall be consulted\u2014",
                },
            ],
            "status": "kept_as_printed",  # owner decision D2, 28 Oct 2026
            "note": "The approved 2026 edition (both uploads) leaves these words out where PDF "
            "211 ends and PDF 212 begins. Two official 2024 editions print them at this place. "
            "By the owner's decision the text is kept exactly as this edition prints it; the "
            "words are not inserted and are not part of the official text shown here.",
        }
    ],
}
