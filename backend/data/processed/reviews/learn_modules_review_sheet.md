# Learn module review sheet

Generated from the committed module records (`backend/data/processed/learn_modules.jsonl`,
SHA-256 `0e8fa182ec1f7532373e128c4745326b11250743f0551bddc71066de77d46063`), derived from the committed Part III extraction (SHA-256 `5e3c6ee9b2fbbc95886861a4f14d26549adea613a43e0b019c59cf5900a3a882`) of
the approved PDF (SHA-256 `4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b`). Nothing on this sheet is a decision: every module below
is an unreviewed draft (ADR 0013, A9).

For each module, open the printed page named and confirm the four checks: the title is the
printed sub-heading character for character, brackets included; its position is its printed
order among the eight titled sub-headings; its linked Articles are exactly those printed under
it, less any omitted Article, in printed order; and the source is the approved PDF, with the
topic `Fundamental Rights` and no objective or body text. Then add one line to
`backend/data/processed/reviews/learn_modules.jsonl`: the template below the module, with
every `<…>` replaced and each check set to `true` only if you confirmed it. An approval needs
all four. Notes are required either way.

One decision per module (R7): an approval, or a rejection followed, after a later review of
the same record, by one approval. A decision binds to the module's review fingerprint: if
the record changes, the decision is stale (A10). Article 31 is printed under the omitted
sub-heading `* * * *` and has no module (A1).

## Module 1 — General

- Order: 1 of 8, in printed order
- Printed sub-heading: `General`
- PDF page 37 (derived reference page 6; the PDF prints no page numbers)
- Articles printed under it: 12, 13
- Articles linked (explains): 12, 13
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `36131c0a5f3b60bc78d591f3634e81ee00224205197b4cc5cb8736fe478b1b82`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 1, "review_sha256": "36131c0a5f3b60bc78d591f3634e81ee00224205197b4cc5cb8736fe478b1b82", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "General"}
```

## Module 2 — Right to Equality

- Order: 2 of 8, in printed order
- Printed sub-heading: `Right to Equality`
- PDF page 37 (derived reference page 6; the PDF prints no page numbers)
- Articles printed under it: 14, 15, 16, 17, 18
- Articles linked (explains): 14, 15, 16, 17, 18
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `1c61832445945e734ef5e9be07955690af13c38f7d0d6f5ea96caa89a5a88f4f`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 2, "review_sha256": "1c61832445945e734ef5e9be07955690af13c38f7d0d6f5ea96caa89a5a88f4f", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Right to Equality"}
```

## Module 3 — Right to Freedom

- Order: 3 of 8, in printed order
- Printed sub-heading: `Right to Freedom`
- PDF page 40 (derived reference page 9; the PDF prints no page numbers)
- Articles printed under it: 19, 20, 21, 21A, 22
- Articles linked (explains): 19, 20, 21, 21A, 22
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `55792651f080adb61259be62cbaf06a0b6f7b0838983383fc5b158dad29af5cb`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 3, "review_sha256": "55792651f080adb61259be62cbaf06a0b6f7b0838983383fc5b158dad29af5cb", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Right to Freedom"}
```

## Module 4 — Right against Exploitation

- Order: 4 of 8, in printed order
- Printed sub-heading: `Right against Exploitation`
- PDF page 45 (derived reference page 14; the PDF prints no page numbers)
- Articles printed under it: 23, 24
- Articles linked (explains): 23, 24
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `5589208cec06c41639ff6434e038ccb9f00afecd13db8b89ee3a044ae7485f50`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 4, "review_sha256": "5589208cec06c41639ff6434e038ccb9f00afecd13db8b89ee3a044ae7485f50", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Right against Exploitation"}
```

## Module 5 — Right to Freedom of Religion

- Order: 5 of 8, in printed order
- Printed sub-heading: `Right to Freedom of Religion`
- PDF page 45 (derived reference page 14; the PDF prints no page numbers)
- Articles printed under it: 25, 26, 27, 28
- Articles linked (explains): 25, 26, 27, 28
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `886f2bf72a56da4ce64ba827aef582b7ac0471f192e4fc0f1233366078ace1a6`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 5, "review_sha256": "886f2bf72a56da4ce64ba827aef582b7ac0471f192e4fc0f1233366078ace1a6", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Right to Freedom of Religion"}
```

## Module 6 — Cultural and Educational Rights

- Order: 6 of 8, in printed order
- Printed sub-heading: `Cultural and Educational Rights`
- PDF page 46 (derived reference page 15; the PDF prints no page numbers)
- Articles printed under it: 29, 30
- Articles linked (explains): 29, 30
- Printed but not linked (omitted, A8): none
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `222de95e3d36296d68fc3d31c61c444fc3af9df297cfd75b07068b593c02ed27`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 6, "review_sha256": "222de95e3d36296d68fc3d31c61c444fc3af9df297cfd75b07068b593c02ed27", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Cultural and Educational Rights"}
```

## Module 7 — [Saving of Certain Laws]

- Order: 7 of 8, in printed order
- Printed sub-heading: `[Saving of Certain Laws]`
- PDF page 47 (derived reference page 16; the PDF prints no page numbers)
- Articles printed under it: 31A, 31B, 31C, 31D
- Articles linked (explains): 31A, 31B, 31C
- Printed but not linked (omitted, A8): 31D
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `9b02ecb44dd7ee067b1d40f7b2e6f07c3e3bba47ac79183f8f58302d08000068`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 7, "review_sha256": "9b02ecb44dd7ee067b1d40f7b2e6f07c3e3bba47ac79183f8f58302d08000068", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "[Saving of Certain Laws]"}
```

## Module 8 — Right to Constitutional Remedies

- Order: 8 of 8, in printed order
- Printed sub-heading: `Right to Constitutional Remedies`
- PDF page 50 (derived reference page 19; the PDF prints no page numbers)
- Articles printed under it: 32, 32A, 33, 34, 35
- Articles linked (explains): 32, 33, 34, 35
- Printed but not linked (omitted, A8): 32A
- Topic: Fundamental Rights; objective and body: none
- Review SHA-256: `bcc2407a2cc39eff1df6662f274e844801b7e1e4e309cf07b5ae6f8268d20902`

- [ ] The title is the printed sub-heading, character for character
- [ ] The order is the printed order among the eight titled sub-headings
- [ ] The linked Articles are those printed under it, less any omitted, in order
- [ ] The source is the approved PDF; topic as above; no objective or body

Ledger line (template, not a decision):

```json
{"checks": {"articles_match_printed_list": "<true|false>", "order_matches_print": "<true|false>", "source_and_empty_text_confirmed": "<true|false>", "title_matches_printed_heading": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "order_index": 8, "review_sha256": "bcc2407a2cc39eff1df6662f274e844801b7e1e4e309cf07b5ae6f8268d20902", "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "title": "Right to Constitutional Remedies"}
```
