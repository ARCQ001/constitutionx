# Constitution Amendment Acts: consolidated decision batch (31 Oct 2026)

For the owner's decision. Nothing here is published: the Acts are drafts, the demo serves no Act, and the Acts have no review ledger or apply step yet (only the draft loader and test-database fixture verification). Decisions can be recorded once that tooling exists.

- Extraction: `backend/data/processed/amendment_acts.jsonl`, SHA-256 `c14821821751309ca04bff01438752ea3117e00b214bb33c943390e2cf3dbf08`; 106 Acts, 498 sections, 0 extraction problems.
- Source: the Legislative Department's official files (inventory of 29 Oct; one English enacted-text file per Act).
- **Ready for a decision: 98 Acts.** **Held: 8 Acts**: 15, 72, 75, 97, 101, 102, 103, 105. Seven are read only by OCR and not yet compared with their page images; Act 75 was compared on 31 Oct but shows three marks the scan leaves ambiguous (see below).

## What changed on 31 Oct

1. **Extraction defect fixed (all text-layer Acts).** One page-furniture rule, meant for the signing officer's name line (e.g. "K. N. SINGH,"), ran case-insensitively and deleted any line holding a single word and a comma ("Constitution,", "constituencies,", "forestry,"). Made case-sensitive. **1845 words restored in 84 Acts**, every change a pure insertion of words present in the file's own text layer; no other text changed. Confirmed on the page image for Act 73, page 10 ("such constituencies, made").
2. **Section boundaries (checked against the page images).**
   - Act 7: 29 sections (the draft had taken the new First Schedule's table rows for sections 1-14). The file prints section 1 without the figure "1." (number editorial; heading printed). The Act's own Schedule ("See section 29") is kept out of section 29, as for every Act.
   - Act 73: 4 sections (the draft had split the Eleventh Schedule's entries into sections 3-12). **Source defect:** the official file does not print the opening lines of sections 3 and 4 (page 10 runs from section 2 straight to "Constitution, after sub-clause (b)", and from section 3 to "Constitution, the following Schedule shall be added"). Their numbers are editorial, their headings are not printed, no words are supplied, and the Article that section 3 amends is not named in the file, so it has no provision link.
   - Act 74: 4 sections (the draft had split the Twelfth Schedule's entries 5-18 into sections); the Schedule is part of section 4.
3. **OCR text compared with the page images:** Acts 94 and 96 (one page each) on 31 Oct; Act 98 earlier. Each correction is listed in `docs/content-review/amendment-acts-corrections.json` with its page and reason (e.g. Act 94 "[12th fine, 2006.]" → "[12th June, 2006.]"; margin headings removed from the lines; the signing officer's and printer's lines removed).

## Held Acts

| Act | Pages | Words | Why held |
|---:|---:|---:|---|
| 15 | 4 | 1244 | read only by OCR; each page still to be compared with its image |
| 72 | 2 | 295 | read only by OCR; each page still to be compared with its image |
| 75 | 2 | 216 | compared with its images on 31 Oct: page 2 and most of page 1 read clearly, but section 2 shows three marks the scan leaves ambiguous between a full stop and a comma ("clause (2).—", "rent. its", "inserted. namely"); the approved Constitution prints Article 323B(2)(h) as "rent, its". Needs a cleaner official copy or your decision; a handwritten commencement note ("15-5-1994 vide S.O. 372(E)") on page 1 is not printed text |
| 97 | 5 | 2205 | read only by OCR; each page still to be compared with its image |
| 101 | 6 | 2448 | read only by OCR; each page still to be compared with its image |
| 102 | 3 | 984 | read only by OCR; each page still to be compared with its image |
| 103 | 2 | 397 | read only by OCR; each page still to be compared with its image |
| 105 | 2 | 467 | read only by OCR; each page still to be compared with its image |

## Every Act

Status *ready* means: text from a readable text layer, or OCR compared with every page image; sections and links as drafted. Fingerprint = the first 12 characters of the enacted text's SHA-256.

| Act | Year | Sections | Links | Text from | Fingerprint | Status | Notes |
|---:|---:|---:|---:|---|---|---|---|
| 1 | 1951 | 14 | 14 | text layer | `e646bf0b0b79` | ready | 68 words restored |
| 2 | 1952 | 2 | 1 | text layer | `e77703544273` | ready |  |
| 3 | 1954 | 2 | 1 | text layer | `caf681807037` | ready | 5 words restored |
| 4 | 1955 | 5 | 4 | text layer | `6c657c3b00b0` | ready | 18 words restored |
| 5 | 1955 | 2 | 1 | text layer | `e138bbb596a2` | ready | 2 words restored |
| 6 | 1956 | 4 | 3 | text layer | `91dc642ed419` | ready | 14 words restored |
| 7 | 1956 | 29 | 28 | text layer | `5f8ce5a8131d` | ready | s.1: The file prints this section without the figure '1.; 51 words restored |
| 8 | 1959 | 2 | 1 | text layer | `4a55d879cfb0` | ready | The file prints a Statement of Objects and Reasons for the Constitution (Fourth Amendment) Bill, not this Act's; it is not attached.; 24 words restored |
| 9 | 1960 | 3 | 1 | text layer | `f45d9d0e5209` | ready | 17 words restored |
| 10 | 1961 | 3 | 2 | text layer | `d9a2ec0e5816` | ready | 65 words restored |
| 11 | 1961 | 1 | 2 | text layer | `3b488a0dcfd1` | ready | 7 words restored |
| 12 | 1962 | 3 | 2 | text layer | `9c0f38758c97` | ready | 11 words restored |
| 13 | 1962 | 2 | 0 | text layer | `a25d82297958` | ready | 36 words restored |
| 14 | 1962 | 7 | 5 | text layer | `7a9b91974ca3` | ready | 24 words restored |
| 15 | 1963 | 8 | 10 | OCR | `5e823dda83a0` | held | 4 words restored |
| 16 | 1963 | 5 | 4 | text layer | `f9bc692861ff` | ready | 12 words restored |
| 17 | 1964 | 3 | 2 | text layer | `360c11c81c0d` | ready | 16 words restored |
| 18 | 1966 | 2 | 1 | text layer | `bc407a6ec447` | ready | 7 words restored |
| 19 | 1966 | 2 | 1 | text layer | `6d0d927ff9c5` | ready | 7 words restored |
| 20 | 1966 | 2 | 1 | text layer | `ef28f4faf423` | ready | 25 words restored |
| 21 | 1967 | 2 | 1 | text layer | `b5deda9e565a` | ready | 2 words restored |
| 22 | 1969 | 4 | 3 | text layer | `f5d093351be8` | ready | 18 words restored |
| 23 | 1969 | 5 | 4 | text layer | `aaa60fd0b772` | ready | 13 words restored |
| 24 | 1971 | 3 | 2 | text layer | `f08244564788` | ready | 8 words restored |
| 25 | 1971 | 3 | 2 | text layer | `826bef52a733` | ready | 10 words restored |
| 26 | 1971 | 4 | 2 | text layer | `22423eef9d20` | ready |  |
| 27 | 1971 | 5 | 4 | text layer | `397b2dcb7820` | ready | 26 words restored |
| 28 | 1972 | 3 | 2 | text layer | `7ec17700ae99` | ready | 19 words restored |
| 29 | 1972 | 2 | 1 | text layer | `4e73df581310` | ready | 9 words restored |
| 30 | 1972 | 3 | 1 | text layer | `c944cdb2b28f` | ready | 12 words restored |
| 31 | 1973 | 4 | 3 | text layer | `52326952a7aa` | ready | 22 words restored |
| 32 | 1973 | 4 | 3 | text layer | `8a07868b9500` | ready | 54 words restored |
| 33 | 1974 | 3 | 2 | text layer | `5b30d4979369` | ready | 10 words restored |
| 34 | 1974 | 2 | 1 | text layer | `e7cf6cbff3c8` | ready | 5 words restored |
| 35 | 1974 | 5 | 4 | text layer | `210599ec1fdd` | ready | 50 words restored |
| 36 | 1975 | 5 | 3 | text layer | `486bb98b8899` | ready | 33 words restored |
| 37 | 1975 | 3 | 2 | text layer | `6116d3a818f6` | ready | 12 words restored |
| 38 | 1975 | 8 | 7 | text layer | `9a558b165c8f` | ready | 36 words restored |
| 39 | 1975 | 5 | 4 | text layer | `9a59e69f367f` | ready | 18 words restored |
| 40 | 1976 | 3 | 2 | text layer | `bce43af609ba` | ready | 18 words restored |
| 41 | 1976 | 2 | 1 | text layer | `f8540b46666d` | ready | 16 words restored |
| 42 | 1976 | 59 | 41 | text layer | `8d00005fd386` | ready | 255 words restored |
| 43 | 1977 | 11 | 10 | text layer | `700f572848a2` | ready | 18 words restored |
| 44 | 1978 | 45 | 42 | text layer | `90f5d98ae3ab` | ready | 161 words restored |
| 45 | 1980 | 2 | 1 | text layer | `ee720591f9ee` | ready | 3 words restored |
| 46 | 1982 | 6 | 4 | text layer | `e1a1f69e7335` | ready | 83 words restored |
| 47 | 1984 | 2 | 1 | text layer | `01a8dea16c4d` | ready | 6 words restored |
| 48 | 1984 | 2 | 1 | text layer | `a14c7000d1c7` | ready | 8 words restored |
| 49 | 1984 | 4 | 3 | text layer | `dba2c4d79a27` | ready | 21 words restored |
| 50 | 1984 | 2 | 1 | text layer | `0fb9453cf151` | ready |  |
| 51 | 1984 | 3 | 2 | text layer | `aec5a4fa850c` | ready | 9 words restored |
| 52 | 1985 | 8 | 5 | text layer | `ed59bc7f59e7` | ready | 47 words restored |
| 53 | 1986 | 2 | 1 | text layer | `610efd4d0285` | ready | 10 words restored |
| 54 | 1986 | 4 | 3 | text layer | `9e14c1c4bf7d` | ready | 9 words restored |
| 55 | 1986 | 2 | 1 | text layer | `330fbb28b063` | ready | 12 words restored |
| 56 | 1987 | 2 | 1 | text layer | `125db2464377` | ready | 5 words restored |
| 57 | 1987 | 2 | 1 | text layer | `c08a406a40e6` | ready | 17 words restored |
| 58 | 1987 | 3 | 1 | text layer | `84d5d0ac47b8` | ready | 14 words restored |
| 59 | 1988 | 3 | 2 | text layer | `2fdc2e42038e` | ready | 23 words restored |
| 60 | 1988 | 2 | 1 | text layer | `6191a49c1426` | ready | 11 words restored |
| 61 | 1988 | 2 | 1 | text layer | `75ca7c142212` | ready | 3 words restored |
| 62 | 1989 | 2 | 1 | text layer | `fd3cd9f1d8af` | ready | 4 words restored |
| 63 | 1989 | 3 | 2 | text layer | `bbf43851e1ea` | ready | 5 words restored |
| 64 | 1990 | 2 | 1 | text layer | `32cac77724de` | ready | 5 words restored |
| 65 | 1990 | 2 | 1 | text layer | `2bcaf21d4d66` | ready | 15 words restored |
| 66 | 1990 | 2 | 1 | text layer | `1e45822119fe` | ready | 6 words restored |
| 67 | 1990 | 2 | 1 | text layer | `8b1e0be836b1` | ready | 8 words restored |
| 68 | 1991 | 2 | 1 | text layer | `cfb53efd635e` | ready | 11 words restored |
| 69 | 1991 | 1 | 0 | text layer | `dc61d6365cdb` | ready | 15 words restored |
| 70 | 1992 | 3 | 2 | text layer | `6c336668822c` | ready | The file prints a Statement of Objects and Reasons for the Constitution (Sixty-ninth Amendment) Bill, not this Act's; it is not attached.; 5 words restored |
| 71 | 1992 | 2 | 1 | text layer | `99f6d8e29d8c` | ready | 3 words restored |
| 72 | 1992 | 2 | 0 | OCR | `903693f32a64` | held |  |
| 73 | 1992 | 4 | 0 | text layer | `2a7562598cbe` | ready | s.3: Source defect: the official file does not print this section's opening line (page 10 runs from the end of section 2 straight to 'Constitution, after sub-clause (b)').; s.4: Source defect: the official file does not print this section's opening line (page 10 runs from section 3 straight to 'Constitution, the following Schedule shall be added').; 95 words restored |
| 74 | 1992 | 4 | 2 | text layer | `17f2934c4085` | ready | s.4: The Twelfth Schedule this section adds (entries 1-18) is part of the section; an earlier draft split its entries into sections 5-18.; 85 words restored |
| 75 | 1993 | 2 | 1 | OCR | `23c91acadb47` | held |  |
| 76 | 1994 | 2 | 1 | text layer | `5821d0731315` | ready | 23 words restored |
| 77 | 1995 | 2 | 1 | text layer | `c1b9f120e7e1` | ready | 9 words restored |
| 78 | 1995 | 2 | 1 | text layer | `091e824201cc` | ready | 11 words restored |
| 79 | 1999 | 2 | 1 | text layer | `26b166464425` | ready |  |
| 80 | 1999 | 4 | 2 | text layer | `1f3ae25a3d1e` | ready |  |
| 81 | 2000 | 2 | 1 | text layer | `0a5fe5d3b2c7` | ready |  |
| 82 | 2000 | 2 | 0 | text layer | `eb0a30216309` | ready | 4 words restored |
| 83 | 2000 | 2 | 1 | text layer | `c275f333addb` | ready |  |
| 84 | 2002 | 7 | 6 | text layer | `4670a33fc301` | ready | 1 words restored |
| 85 | 2001 | 2 | 1 | text layer | `1b1361825ae7` | ready |  |
| 86 | 2002 | 4 | 3 | text layer | `dffd7a030c58` | ready | 4 words restored |
| 87 | 2003 | 6 | 4 | text layer | `35bff13d5b45` | ready |  |
| 88 | 2003 | 4 | 3 | text layer | `5e73c04d6afa` | ready |  |
| 89 | 2003 | 3 | 2 | text layer | `78c4ab9b372c` | ready | 3 words restored |
| 90 | 2003 | 2 | 1 | text layer | `fdc9e50c4a82` | ready | 2 words restored |
| 91 | 2003 | 5 | 3 | text layer | `cad49c378b12` | ready | 1 words restored |
| 92 | 2003 | 2 | 1 | text layer | `2b681bf7c494` | ready |  |
| 93 | 2005 | 2 | 0 | text layer | `11ecc03fcd64` | ready | 4 words restored |
| 94 | 2006 | 2 | 1 | OCR | `2d21c6e141e0` | ready | OCR checked against images (6 corrections) |
| 95 | 2009 | 2 | 1 | text layer | `e444c45f0d8e` | ready | 2 words restored |
| 96 | 2011 | 2 | 1 | OCR | `db6048d330d6` | ready | OCR checked against images (5 corrections) |
| 97 | 2011 | 4 | 0 | OCR | `94d5338fdd0d` | held | 2 words restored |
| 98 | 2012 | 2 | 1 | OCR | `090abd8b0e1c` | ready | OCR checked against images (6 corrections) |
| 99 | 2014 | 10 | 9 | text layer | `1a7b20433d78` | ready |  |
| 100 | 2015 | 3 | 0 | text layer | `93da9954d450` | ready |  |
| 101 | 2016 | 20 | 16 | OCR | `f25ed54fcf28` | held |  |
| 102 | 2018 | 5 | 3 | OCR | `01d0ed5a3896` | held | 1 words restored |
| 103 | 2019 | 3 | 2 | OCR | `46f7926f3d76` | held |  |
| 104 | 2019 | 2 | 1 | text layer | `d3f1a9ef1107` | ready |  |
| 105 | 2021 | 4 | 3 | OCR | `d19b3df8e6e6` | held |  |
| 106 | 2023 | 6 | 2 | text layer | `32e9abd3b082` | ready | 2 words restored |

## Decisions requested

1. Accept the extraction-rule fix and the section boundaries above (Acts 7, 73, 74), including the disclosed editorial numbers in Acts 7 and 73.
2. Decide the 98 ready Acts once the Acts review ledger exists, bound to the fingerprints above.
3. The 8 held Acts come back in a later batch after each page is compared with its image.
