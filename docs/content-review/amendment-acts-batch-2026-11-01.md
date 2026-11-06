# Constitution Amendment Acts: consolidated decision batch (1 Nov 2026)

For the owner's decision. Nothing here is published: the Acts are drafts and the demo serves no Act. The earlier Learn approval does not approve any Act. This batch supersedes `amendment-acts-batch-2026-10-31.md`: its fingerprints are no longer current, and a decision bound to one of them would be refused as stale.

**Publishing path (built 1 Nov).** A decision is recorded with `scripts/record_owner_decision.py` (kind `amendment_act`), bound to the Act's exact version (its decision fingerprint below) and its official file. The Acts are loaded as drafts and `scripts/amendments/review.py apply` publishes only what the ledger approves. Tested on the test database: exact-version binding; stale, unchecked or wrong-file decisions refused; a draft unlike the decided version refused; idempotent; sections, provision links, bookmarks and the offline copy served once approved.

**The exact text** of every Act, with its sections, pages, provision links, source defects and fingerprints, is in `amendment-acts-batch-2026-11-01.html` (one page, opens offline). Full fingerprints: `amendment-acts-batch-2026-11-01.json`. Corrections, page by page: `amendment-acts-corrections.json`.

- Extraction: `backend/data/processed/amendment_acts.jsonl`, SHA-256 `597d86c8375b147b23e2aaa1a994ae67613708f54fe2e21631b4fcbc68ffb692`; 106 Acts, 502 sections, 0 extraction problems.
- Source: the Legislative Department's official files (one English enacted-text file per Act).
- **Ready for a decision: 103 Acts.** **Held: 3 Acts**: 15, 72, 75.

## What changed since the first draft

1. **Extraction defect fixed (every text-layer Act).** A page-furniture rule meant for the signing officer's name line ran case-insensitively and deleted any line holding one word and a comma. 1838 words restored in 81 Acts, every change a pure insertion of words in the file's own text layer.
2. **Section boundaries (against the page images):** Act 7 (29 sections; section 1 printed without its figure), Act 73 (4 sections; **source defect**: the file does not print the opening lines of sections 3 and 4, whose numbers are editorial and whose words are not supplied), Act 74 (4 sections).
3. **OCR compared with every page image:** Acts 15, 72, 75, 94, 96, 97, 98, 101, 102, 103, 105. Margin headings, page heads, the signing officer's and printer's lines, and notes added by hand or typed by the uploader (commencement notes) are removed from the enacted text and recorded.
4. **Ambiguous marks.** In older scans a comma can print without its tail and read as a full stop. Inside text an Act inserts into the Constitution, the mark is settled from the approved Constitution's own printing of the same words (Act 72, Article 332(3B); Act 75, Article 323B(2)(h), "rent, its"; Act 15, Article 316(1A)). Where no clearer official printing exists, the mark is kept as the scan shows it, listed, and the Act is held (Acts 15, 72, 75). For Act 75 no clearer official copy was found: the Legislative Department's file is the Gazette copy itself, and the National Portal's typed copy is no longer published.
5. **The Gazette's own misprints are kept as printed** and listed in each Act's notes (for example Act 97 prints "officer bearer", "memebrs" and "243.ZQ."); the approved Constitution's wording is not substituted.

## Held Acts

| Act | Pages | Why held |
|---:|---:|---|
| 15 | 4 | page 1, section 4: the scan shows 'In article 217 of the Constitution.—' (a full stop or a comma whose tail did not print) |
| 72 | 2 | page 1, assent line: the scan shows '[4th December. 1992.]' (a full stop or a comma whose tail did not print); page 1, section 1(2): the scan shows 'Official Gazette. appoint' (a full stop or a comma whose tail did not print) |
| 75 | 2 | page 1, section 2: the scan shows 'in clause (2).—' (a full stop or a comma whose tail did not print); page 1, section 2(a): the scan shows 'shall be inserted. namely:—' (a full stop or a comma whose tail did not print) |

## Every Act

*Ready*: text from a readable text layer, or OCR compared with every page image and no ambiguous mark. *Decision fingerprint*: what a decision binds to (first 16 of 64 characters; all 64 in the HTML and JSON).

| Act | Year | Sections | Links | Text from | Decision fingerprint | Status | Notes |
|---:|---:|---:|---:|---|---|---|---|
| 1 | 1951 | 14 | 14 | text layer | `3f604abbe4c8becc` | ready | 68 words restored |
| 2 | 1952 | 2 | 1 | text layer | `2ccf40cb2e7496b7` | ready |  |
| 3 | 1954 | 2 | 1 | text layer | `21d3e1bf0138e0f5` | ready | 5 words restored |
| 4 | 1955 | 5 | 4 | text layer | `335276ea70b301ba` | ready | 18 words restored |
| 5 | 1955 | 2 | 1 | text layer | `4bc38e816179b9f5` | ready | 2 words restored |
| 6 | 1956 | 4 | 3 | text layer | `c117e31be0fb4a20` | ready | 14 words restored |
| 7 | 1956 | 29 | 28 | text layer | `8babee69d2278565` | ready | s.1: The file prints this section without the figure '1.; 51 words restored |
| 8 | 1959 | 2 | 1 | text layer | `24cbc8753d82c2ca` | ready | The file prints a Statement of Objects and Reasons for the Constitution (Fourth Amendment) Bill, not this Act's; it is not attached.; 24 words restored |
| 9 | 1960 | 3 | 1 | text layer | `66ec5082fb2a8dd5` | ready | 17 words restored |
| 10 | 1961 | 3 | 2 | text layer | `e050e5142d4219a0` | ready | 65 words restored |
| 11 | 1961 | 1 | 2 | text layer | `6218d062b3e41ac4` | ready | 7 words restored |
| 12 | 1962 | 3 | 2 | text layer | `ca9555afa4008b47` | ready | 11 words restored |
| 13 | 1962 | 2 | 0 | text layer | `dc8367fe27323183` | ready | 36 words restored |
| 14 | 1962 | 7 | 5 | text layer | `f6dbe48eff1d90e4` | ready | 24 words restored |
| 15 | 1963 | 12 | 11 | OCR | `0b44c9ee0dbf1094` | held | OCR checked against every page image (6 corrections); page 4 also prints, after a rule, the Constitution (Sixteenth Amendment) Act, 1963, struck through by hand: it is not part of this Act and is removed; the margin heading of section 12 prints 'Amendment of he Seventh Schedule' (a letter did not print); recorded as 'Amendment of the Seventh Schedule'; the mark after 'shall' in the inserted clause (1A) of article 316 prints faintly; it is a comma, as the OCR reads it and as the approved Constitution prints the same words in Article 316(1A); AMBIGUOUS: page 1, section 4: the scan shows 'In article 217 of the Constitution.—' (a full stop or a comma whose tail did not print) |
| 16 | 1963 | 5 | 4 | text layer | `c114bf2b0d7a4515` | ready | 12 words restored |
| 17 | 1964 | 3 | 2 | text layer | `a71636d3e12beb58` | ready | 16 words restored |
| 18 | 1966 | 2 | 1 | text layer | `d70ba03b08406480` | ready | 7 words restored |
| 19 | 1966 | 2 | 1 | text layer | `722a90c458146f28` | ready | 7 words restored |
| 20 | 1966 | 2 | 1 | text layer | `0c13af0bc2b8328c` | ready | 25 words restored |
| 21 | 1967 | 2 | 1 | text layer | `96accccc30b4ea59` | ready | 2 words restored |
| 22 | 1969 | 4 | 3 | text layer | `094e38d7525f343d` | ready | 18 words restored |
| 23 | 1969 | 5 | 4 | text layer | `dfec7793e8a15b03` | ready | 13 words restored |
| 24 | 1971 | 3 | 2 | text layer | `d1e622fede895f3c` | ready | 8 words restored |
| 25 | 1971 | 3 | 2 | text layer | `2e4354d3628dc251` | ready | 10 words restored |
| 26 | 1971 | 4 | 2 | text layer | `c0e2e0d96d18acde` | ready |  |
| 27 | 1971 | 5 | 4 | text layer | `975a4427160b4a97` | ready | 26 words restored |
| 28 | 1972 | 3 | 2 | text layer | `50bd64c494c5c1b8` | ready | 19 words restored |
| 29 | 1972 | 2 | 1 | text layer | `bfaf535c53c86519` | ready | 9 words restored |
| 30 | 1972 | 3 | 1 | text layer | `71ae0999900c2928` | ready | 12 words restored |
| 31 | 1973 | 4 | 3 | text layer | `f458bb79beb8563d` | ready | 22 words restored |
| 32 | 1973 | 4 | 3 | text layer | `d3b6a468f3a2f48a` | ready | 54 words restored |
| 33 | 1974 | 3 | 2 | text layer | `45eb718f777b3568` | ready | 10 words restored |
| 34 | 1974 | 2 | 1 | text layer | `81dddba94f3d342d` | ready | 5 words restored |
| 35 | 1974 | 5 | 4 | text layer | `2c6677de55126f2a` | ready | 50 words restored |
| 36 | 1975 | 5 | 3 | text layer | `aa46aba68799b10c` | ready | 33 words restored |
| 37 | 1975 | 3 | 2 | text layer | `aed53b3a94b11ee4` | ready | 12 words restored |
| 38 | 1975 | 8 | 7 | text layer | `e29bc68b8f4859f3` | ready | 36 words restored |
| 39 | 1975 | 5 | 4 | text layer | `b6bd0ee7bf915a45` | ready | 18 words restored |
| 40 | 1976 | 3 | 2 | text layer | `8bb22108e47c7769` | ready | 18 words restored |
| 41 | 1976 | 2 | 1 | text layer | `4b55b75a66ee352c` | ready | 16 words restored |
| 42 | 1976 | 59 | 41 | text layer | `2061f70f66679ed7` | ready | 255 words restored |
| 43 | 1977 | 11 | 10 | text layer | `2ad4d2d05ffc55c5` | ready | 18 words restored |
| 44 | 1978 | 45 | 42 | text layer | `e84f9b474fb14007` | ready | 161 words restored |
| 45 | 1980 | 2 | 1 | text layer | `c7041569ee95151e` | ready | 3 words restored |
| 46 | 1982 | 6 | 4 | text layer | `6ef8acb5a08f9c98` | ready | 83 words restored |
| 47 | 1984 | 2 | 1 | text layer | `28bf887d9a34800a` | ready | 6 words restored |
| 48 | 1984 | 2 | 1 | text layer | `def68552e6a07366` | ready | 8 words restored |
| 49 | 1984 | 4 | 3 | text layer | `00cdb245dabac615` | ready | 21 words restored |
| 50 | 1984 | 2 | 1 | text layer | `db7a01a0738e2a25` | ready |  |
| 51 | 1984 | 3 | 2 | text layer | `7d4187860e139463` | ready | 9 words restored |
| 52 | 1985 | 8 | 5 | text layer | `8dd1b73c05ecd9e9` | ready | 47 words restored |
| 53 | 1986 | 2 | 1 | text layer | `7a8e4d3f4cae1860` | ready | 10 words restored |
| 54 | 1986 | 4 | 3 | text layer | `0c7f5cf961f0c47e` | ready | 9 words restored |
| 55 | 1986 | 2 | 1 | text layer | `329f3f665fb30db6` | ready | 12 words restored |
| 56 | 1987 | 2 | 1 | text layer | `e1e4e02dbabaa31e` | ready | 5 words restored |
| 57 | 1987 | 2 | 1 | text layer | `8f274d42c1ef46ac` | ready | 17 words restored |
| 58 | 1987 | 3 | 1 | text layer | `4054623309e86bdf` | ready | 14 words restored |
| 59 | 1988 | 3 | 2 | text layer | `b5fb8c1d154ffeac` | ready | 23 words restored |
| 60 | 1988 | 2 | 1 | text layer | `af9ef5a424b7cd20` | ready | 11 words restored |
| 61 | 1988 | 2 | 1 | text layer | `b9b2084701015258` | ready | 3 words restored |
| 62 | 1989 | 2 | 1 | text layer | `c5a371e18b73b00a` | ready | 4 words restored |
| 63 | 1989 | 3 | 2 | text layer | `f406530b53cd5121` | ready | 5 words restored |
| 64 | 1990 | 2 | 1 | text layer | `58ea9194d3b900e0` | ready | 5 words restored |
| 65 | 1990 | 2 | 1 | text layer | `7fcb396cba883b3b` | ready | 15 words restored |
| 66 | 1990 | 2 | 1 | text layer | `429894a1d3bd9599` | ready | 6 words restored |
| 67 | 1990 | 2 | 1 | text layer | `edc3abeb4828acb3` | ready | 8 words restored |
| 68 | 1991 | 2 | 1 | text layer | `c56ff5aad915a33a` | ready | 11 words restored |
| 69 | 1991 | 1 | 0 | text layer | `2a820998f0512559` | ready | 15 words restored |
| 70 | 1992 | 3 | 2 | text layer | `7946a95f131a7bb6` | ready | The file prints a Statement of Objects and Reasons for the Constitution (Sixty-ninth Amendment) Bill, not this Act's; it is not attached.; 5 words restored |
| 71 | 1992 | 2 | 1 | text layer | `b930462f60156d56` | ready | 3 words restored |
| 72 | 1992 | 2 | 1 | OCR | `15f2f79f10edc310` | held | OCR checked against every page image (15 corrections); AMBIGUOUS: page 1, assent line: the scan shows '[4th December. 1992.]' (a full stop or a comma whose tail did not print); AMBIGUOUS: page 1, section 1(2): the scan shows 'Official Gazette. appoint' (a full stop or a comma whose tail did not print) |
| 73 | 1992 | 4 | 0 | text layer | `b32274b565a45e9d` | ready | s.3: Source defect: the official file does not print this section's opening line (page 10 runs from the end of section 2 straight to 'Constitution, after sub-clause (b)').; s.4: Source defect: the official file does not print this section's opening line (page 10 runs from section 3 straight to 'Constitution, the following Schedule shall be added').; 95 words restored |
| 74 | 1992 | 4 | 2 | text layer | `7eea1ad9142fe413` | ready | s.4: The Twelfth Schedule this section adds (entries 1-18) is part of the section; an earlier draft split its entries into sections 5-18.; 85 words restored |
| 75 | 1993 | 2 | 1 | OCR | `b022da1c959e159f` | held | OCR checked against every page image (8 corrections); a handwritten note on page 1, '1. (15-5-1994) vide Notification No. S.O. 372(E) dt. 13-5-1994', with a hand-drawn reference mark above 'date' in section 1(2), is a commencement note added by hand, not printed text (removed from the enacted text); the mark after 'rent' in the inserted sub-clause (h) prints like a full stop; it is a comma, as the approved Constitution prints the same words in Article 323B(2)(h); AMBIGUOUS: page 1, section 2: the scan shows 'in clause (2).—' (a full stop or a comma whose tail did not print); AMBIGUOUS: page 1, section 2(a): the scan shows 'shall be inserted. namely:—' (a full stop or a comma whose tail did not print) |
| 76 | 1994 | 2 | 1 | text layer | `134e1f75d9a92755` | ready | 23 words restored |
| 77 | 1995 | 2 | 1 | text layer | `9aa84c4af4c929c5` | ready | 9 words restored |
| 78 | 1995 | 2 | 1 | text layer | `523c7b10ffce8a86` | ready | 11 words restored |
| 79 | 1999 | 2 | 1 | text layer | `08b4dd885db65e36` | ready |  |
| 80 | 1999 | 4 | 2 | text layer | `4fb18eb73b1e71af` | ready |  |
| 81 | 2000 | 2 | 1 | text layer | `13c576f75ce855ea` | ready |  |
| 82 | 2000 | 2 | 0 | text layer | `5e1c8fa54458f8c0` | ready | 4 words restored |
| 83 | 2000 | 2 | 1 | text layer | `66d783077b4a1a3c` | ready |  |
| 84 | 2002 | 7 | 6 | text layer | `0b72744179e4152c` | ready | 1 words restored |
| 85 | 2001 | 2 | 1 | text layer | `89edaba806e5caff` | ready |  |
| 86 | 2002 | 4 | 3 | text layer | `84ee761ca2bb1d6e` | ready | 4 words restored |
| 87 | 2003 | 6 | 4 | text layer | `119779a129837e3a` | ready |  |
| 88 | 2003 | 4 | 3 | text layer | `248f7b260b5f1441` | ready |  |
| 89 | 2003 | 3 | 2 | text layer | `ce347ef9c5532399` | ready | 3 words restored |
| 90 | 2003 | 2 | 1 | text layer | `7b79b1b1f08ded77` | ready | 2 words restored |
| 91 | 2003 | 5 | 3 | text layer | `1c693cb35034ae3e` | ready | 1 words restored |
| 92 | 2003 | 2 | 1 | text layer | `fe7e070d9d175982` | ready |  |
| 93 | 2005 | 2 | 0 | text layer | `3e09b790cfff9abe` | ready | 4 words restored |
| 94 | 2006 | 2 | 1 | OCR | `0be4144a5aac6f0c` | ready | OCR checked against every page image (6 corrections) |
| 95 | 2009 | 2 | 1 | text layer | `d5c1f2dd16d4376b` | ready | 2 words restored |
| 96 | 2011 | 2 | 1 | OCR | `245de8c837704764` | ready | OCR checked against every page image (5 corrections) |
| 97 | 2011 | 4 | 2 | OCR | `6bde1d4c59efc0f9` | ready | OCR checked against every page image (37 corrections); the print itself reads 'officer bearer' (article 243ZH(e)), 'Treasurer of a co-operative society' (no comma), 'memebrs' twice (article 243ZJ(3), third proviso), 'in case' (article 243ZL(1), first proviso) and '243.ZQ.'; kept as printed (the approved Constitution prints 'office bearer', 'Treasurer,', 'members', 'in a case' and '243ZQ.'); pages 4 and 5 print straight quotation marks (articles 243ZL(1) and 243ZR); kept as printed; the margin citation '10 of 1949' beside the Banking Regulation Act, 1949 (article 243ZL(1)) is a marginal note, not part of the line; removed from the text |
| 98 | 2012 | 2 | 1 | OCR | `a6ee575e9a48f937` | ready | OCR checked against every page image (6 corrections) |
| 99 | 2014 | 10 | 9 | text layer | `7f17d568ae848f02` | ready |  |
| 100 | 2015 | 3 | 0 | text layer | `1b1570569e4315c0` | ready |  |
| 101 | 2016 | 20 | 16 | OCR | `d0595f82229b3c10` | ready | OCR checked against every page image (31 corrections); handwritten commencement notes on page 1, '12-09-2016 vide Notification No. S.O. 2915(E) for Sec. 12 dt. 10th Sept, 2016' and '16-09-2016 vide Notification No. S.O. 2986(E) for Sec. 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20 dt. 16th September', with an asterisk added by hand in section 1(2), are not printed text (removed from the enacted text); the print itself reads 'exempted from the goods and services tax' (article 279A(4)(b)) and 'votes cast, and' (article 279A(9)(a)); kept as printed (the approved Constitution prints 'exempted from,' and 'cast; and'); the print mixes straight and curly quotation marks; kept as printed |
| 102 | 2018 | 5 | 4 | OCR | `6f030c613470c647` | ready | OCR checked against every page image (17 corrections); a typed note on page 1, '15/8/2018 vide Notification No. S.O..3989(E) dt.14-8-2018', is the uploader's commencement note, not printed text (removed from the enacted text); the print has no space in 'classes;and' (338B(5)(e)); kept as printed |
| 103 | 2019 | 3 | 2 | OCR | `0b85c8688c58c48d` | ready | OCR checked against every page image (16 corrections); the print itself has no space in 'institutionsincluding', 'existingreservations' and 'eachcategory' (kept as printed; the approved Constitution prints the spaces); section 3's margin heading is cut off after 'Amendment of article' in the file (no heading recorded); a typed note on page 1, '14-01-2019 vide Notification No. S.O.292(E) dt.14th Jan. 2019.', is the uploader's commencement note, not printed text (removed from the enacted text) |
| 104 | 2019 | 2 | 1 | text layer | `ea1389a37ffae9cd` | ready |  |
| 105 | 2021 | 4 | 3 | OCR | `433e3e91635391c3` | ready | OCR checked against every page image (8 corrections); a handwritten note on page 1, '15.9.2021:- Vide notification No. S.O. 4063(E) dated 15.9.2021. w.e.f.', is not printed text (removed from the enacted text) |
| 106 | 2023 | 6 | 2 | text layer | `3b24e8aebfe2c639` | ready | 2 words restored |

## Decisions requested

1. Accept the extraction-rule fix and the section boundaries (Acts 7, 73, 74), including the disclosed editorial numbers in Acts 7 and 73.
2. Decide the 103 ready Acts (approve or reject), each bound to its decision fingerprint. On your words the decisions are recorded, the Acts loaded as drafts on the demo and the approved ones published by the apply step; the Acts screen then serves them.
3. The 3 held Acts (15, 72, 75) have every page compared with its images; each is held only for the listed marks the scan leaves ambiguous. They need a clearer official copy, or your decision on each listed mark (kept as the scan shows it, or read as a comma), after which a new decision fingerprint is issued.
