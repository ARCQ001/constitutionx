# Demo content review package

**Status: UNREVIEWED.** Nothing here is approved, verified, loaded or published. Every decision, reviewer field and timestamp below is left blank for the Content Reviewer (the owner) to fill in. An implementation or test request is never an approval.

Inputs, all committed and unchanged (byte-for-byte SHA-256):

- Approved source PDF: `4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b`
- Part III extraction `backend/data/processed/part_iii_articles.jsonl`: `5e3c6ee9b2fbbc95886861a4f14d26549adea613a43e0b019c59cf5900a3a882` (30 Articles, all approved in `reviews/part_iii.jsonl`)
- Learn module records `backend/data/processed/learn_modules.jsonl`: `0e8fa182ec1f7532373e128c4745326b11250743f0551bddc71066de77d46063`
- Learn review sheet `backend/data/processed/reviews/learn_modules_review_sheet.md`: `b5d9cd3317161d79661a0818a8e17a8cfa168e043c0ac4021386b5042de24600`
- Quiz candidates (this package) `docs/content-review/demo_quiz_candidates.jsonl`: `4bcc7bfc3faa72dc9851acfe9a1dd3f2d96bcac7c72f75b16b1f2f54648cf95f`

## Part A — Learn modules (8)

These are the existing generated records; nothing has been rewritten. The binding review instructions and the exact ledger template for each module are in the committed review sheet above (ADR 0013, A9/A10). To decide, add one line per module to `backend/data/processed/reviews/learn_modules.jsonl` using that template; an approval needs all four checks true, and notes are required either way. The table below is a summary for convenience only.

| # | Printed sub-heading (title) | Printed page (PDF) | Articles linked, in order | Printed, not linked | Review SHA-256 |
|---|---|---|---|---|---|
| 1 | `General` | 6 (37) | 12, 13 | none | `36131c0a5f3b60bc78d591f3634e81ee00224205197b4cc5cb8736fe478b1b82` |
| 2 | `Right to Equality` | 6 (37) | 14, 15, 16, 17, 18 | none | `1c61832445945e734ef5e9be07955690af13c38f7d0d6f5ea96caa89a5a88f4f` |
| 3 | `Right to Freedom` | 9 (40) | 19, 20, 21, 21A, 22 | none | `55792651f080adb61259be62cbaf06a0b6f7b0838983383fc5b158dad29af5cb` |
| 4 | `Right against Exploitation` | 14 (45) | 23, 24 | none | `5589208cec06c41639ff6434e038ccb9f00afecd13db8b89ee3a044ae7485f50` |
| 5 | `Right to Freedom of Religion` | 14 (45) | 25, 26, 27, 28 | none | `886f2bf72a56da4ce64ba827aef582b7ac0471f192e4fc0f1233366078ace1a6` |
| 6 | `Cultural and Educational Rights` | 15 (46) | 29, 30 | none | `222de95e3d36296d68fc3d31c61c444fc3af9df297cfd75b07068b593c02ed27` |
| 7 | `[Saving of Certain Laws]` | 16 (47) | 31A, 31B, 31C | 31D | `9b02ecb44dd7ee067b1d40f7b2e6f07c3e3bba47ac79183f8f58302d08000068` |
| 8 | `Right to Constitutional Remedies` | 19 (50) | 32, 33, 34, 35 | 32A | `bcc2407a2cc39eff1df6662f274e844801b7e1e4e309cf07b5ae6f8268d20902` |

Each module has topic `Fundamental Rights` and no objective or body text. Article 31 is printed under the omitted sub-heading `* * * *` and has no module.

Decision checklist (one ledger line per module; leave unfilled until reviewed):

| # | Decision (approved / rejected) | Notes | Reviewer email | Reviewed at (UTC) |
|---|---|---|---|---|
| 1 |  |  |  |  |
| 2 |  |  |  |  |
| 3 |  |  |  |  |
| 4 |  |  |  |  |
| 5 |  |  |  |  |
| 6 |  |  |  |  |
| 7 |  |  |  |  |
| 8 |  |  |  |  |

## Part B — Demonstration quiz candidates (5 quizzes × 2 questions)

- Supported types only: `mcq` (exactly one correct option, REQ-QZ-004) and `true_false`.
- Each question cites one approved Part III Article, with page, source and text fingerprint.
- **Constitutional text** is quoted verbatim from the approved extraction; every prompt, option and explanation is an **educational paraphrase drafted by an AI agent** (`origin: ai_generated`), so REQ-QZ-004's gate applies: one correct answer, referenced Article exists, explanation grounded with a citation, no near-duplicate, difficulty assigned, and a recorded human review.
- `review_sha256` is the SHA-256 of the canonical JSON of that record in `demo_quiz_candidates.jsonl` (keys sorted, no spaces, without the `review_sha256` field). A decision binds to it: if the record changes, the decision is stale.
- In the app, `mcq` questions show the instruction “Select every answer that applies” (owner decision); with one correct option, choosing only that option scores correct.

### Article 14: Equality before law  (`demo-quiz-1`)

Related Learn module: Right to Equality. Source: Article 14, printed page 6 (PDF 37); article text SHA-256 `eba28fd258b60ba34d2d63648e6be4709029a77df1bd32bc7c851308781fa4b3`.

Constitutional text (verbatim from the approved extraction):

> 14. Equality before law.—The State shall not deny to any person equality before the law or the equal protection of the laws within the territory of India.

**demo-quiz-1-q1** — `mcq`, difficulty `easy` — review SHA-256 `6a9359c5eed6cec4722c01055539fd2af0280947d34b07bb0e436668c999f6a4`

- Prompt (paraphrase): Under Article 14, to whom may the State not deny equality before the law?
  - (a) Only citizens of India
  - (b) Any person within the territory of India ← proposed correct
  - (c) Only adults living in India
  - (d) Only people who pay taxes in India
- Explanation (paraphrase, with citation): Article 14 says the State shall not deny equality before the law to "any person" within the territory of India; it is not limited to citizens. (Art. 14, printed p. 6)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

**demo-quiz-1-q2** — `true_false`, difficulty `easy` — review SHA-256 `c74ee011e914e1526bc63b9c0d8b7c5e3d570daeca56ddbb71d23d2d69bf5a5e`

- Prompt (paraphrase): Article 14 refers both to equality before the law and to the equal protection of the laws.
  - Proposed correct answer: **True**
- Explanation (paraphrase, with citation): The text names both: "equality before the law or the equal protection of the laws". (Art. 14, printed p. 6)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

### Article 17: Abolition of Untouchability  (`demo-quiz-2`)

Related Learn module: Right to Equality. Source: Article 17, printed page 9 (PDF 40); article text SHA-256 `05d79008a95b948c7b4442031f6b56ff4553f6f26235d90e08d82e5928b2f300`.

Constitutional text (verbatim from the approved extraction):

> 17. Abolition of Untouchability.—“Untouchability” is abolished and its practice in any form is forbidden. The enforcement of any disability arising out of “Untouchability” shall be an offence punishable in accordance with law.

**demo-quiz-2-q1** — `mcq`, difficulty `easy` — review SHA-256 `498a79768dd6fd3cecbec93f02391b79e272eb0766910f4afb7cc263eacc7d6d`

- Prompt (paraphrase): What does Article 17 do with “Untouchability”?
  - (a) Permits it in private places
  - (b) Abolishes it and forbids its practice in any form ← proposed correct
  - (c) Leaves the matter to each State
  - (d) Abolishes it only in public employment
- Explanation (paraphrase, with citation): Article 17 says “Untouchability” is abolished and its practice in any form is forbidden. (Art. 17, printed p. 9)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

**demo-quiz-2-q2** — `true_false`, difficulty `easy` — review SHA-256 `fbe314f935b98bbb5f4e4378868e3981e3b3fa7361cee4f3639995f7606c36d3`

- Prompt (paraphrase): Under Article 17, enforcing any disability arising out of “Untouchability” is an offence punishable in accordance with law.
  - Proposed correct answer: **True**
- Explanation (paraphrase, with citation): The second sentence of Article 17 makes enforcing such a disability an offence punishable in accordance with law. (Art. 17, printed p. 9)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

### Article 21: Life and personal liberty  (`demo-quiz-3`)

Related Learn module: Right to Freedom. Source: Article 21, printed page 11 (PDF 42); article text SHA-256 `dd9bbbe29e452c79256a9a745a721a28fd9149bff255bd0f5ffce50199a2c02b`.

Constitutional text (verbatim from the approved extraction):

> 21. Protection of life and personal liberty.—No person shall be deprived of his life or personal liberty except according to procedure established by law.

**demo-quiz-3-q1** — `mcq`, difficulty `easy` — review SHA-256 `1b3fa75cf2301469d059dad073e2220e289d89f6708db315562afb73e57bc219`

- Prompt (paraphrase): Under Article 21, a person may be deprived of life or personal liberty only:
  - (a) By the order of a police officer
  - (b) According to procedure established by law ← proposed correct
  - (c) During a declared emergency
  - (d) With the person's written consent
- Explanation (paraphrase, with citation): Article 21 allows deprivation of life or personal liberty only "according to procedure established by law". (Art. 21, printed p. 11)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

**demo-quiz-3-q2** — `true_false`, difficulty `easy` — review SHA-256 `df58c99fcded00a9aa44b1f283c8a7a0c3b3a4b2beea293766d9e4e6dc33e96a`

- Prompt (paraphrase): The text of Article 21 protects only citizens of India.
  - Proposed correct answer: **False**
- Explanation (paraphrase, with citation): The text begins "No person shall be deprived"; it does not limit the protection to citizens. (Art. 21, printed p. 11)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

### Article 21A: Right to education  (`demo-quiz-4`)

Related Learn module: Right to Freedom. Source: Article 21A, printed page 11 (PDF 42); article text SHA-256 `df6e450fb88a89a876d8ed9f714218d29a5f2fedb3553fdf4e50a44b1d7acf7b`.

Constitutional text (verbatim from the approved extraction):

> [^1][21A. Right to education.—The State shall provide free and compulsory education to all children of the age of six to fourteen years in such manner as the State may, by law, determine.]
> ---
> [^1]: Ins. by the Constitution (Eighty-sixth Amendment) Act, 2002, s. 2 (w.e.f. 1-4-2010).

**demo-quiz-4-q1** — `mcq`, difficulty `easy` — review SHA-256 `a0fe995e6b46f13e09b160ad1485aaac25d5ea984598899bbfbfe7eb8a740169`

- Prompt (paraphrase): Article 21A requires the State to provide free and compulsory education to children of which age group?
  - (a) Three to ten years
  - (b) Six to fourteen years ← proposed correct
  - (c) Six to eighteen years
  - (d) Five to fifteen years
- Explanation (paraphrase, with citation): Article 21A names "all children of the age of six to fourteen years". (Art. 21A, printed p. 11)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

**demo-quiz-4-q2** — `true_false`, difficulty `easy` — review SHA-256 `3517c5facac284a33e644eab0376376acb75621b8acd33bd570b436621a55124`

- Prompt (paraphrase): Article 21A was part of the Constitution as originally adopted.
  - Proposed correct answer: **False**
- Explanation (paraphrase, with citation): The approved text's footnote records that Article 21A was inserted by the Constitution (Eighty-sixth Amendment) Act, 2002, s. 2 (w.e.f. 1-4-2010). (Art. 21A, printed p. 11)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

### Article 24: Children in factories  (`demo-quiz-5`)

Related Learn module: Right against Exploitation. Source: Article 24, printed page 14 (PDF 45); article text SHA-256 `ca89bbe303a72c95f08c956dc24d29c635aba808fe92315d6b143b4334e84ef7`.

Constitutional text (verbatim from the approved extraction):

> 24. Prohibition of employment of children in factories, etc.—No child below the age of fourteen years shall be employed to work in any factory or mine or engaged in any other hazardous employment.

**demo-quiz-5-q1** — `mcq`, difficulty `easy` — review SHA-256 `44bd9415f8404ab548d217bd26c033228b9698ca82691d50f184a00ca6b09263`

- Prompt (paraphrase): Article 24 prohibits employing a child below what age to work in any factory or mine?
  - (a) Twelve years
  - (b) Fourteen years ← proposed correct
  - (c) Sixteen years
  - (d) Eighteen years
- Explanation (paraphrase, with citation): Article 24 refers to "No child below the age of fourteen years". (Art. 24, printed p. 14)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

**demo-quiz-5-q2** — `true_false`, difficulty `easy` — review SHA-256 `f05ad436591765161ae74dfc70f5f346a7f167d24ddfdbabcac5d64da9cd5f09`

- Prompt (paraphrase): Article 24 covers factories only, and says nothing about mines or other hazardous employment.
  - Proposed correct answer: **False**
- Explanation (paraphrase, with citation): Article 24 covers "any factory or mine" and "any other hazardous employment". (Art. 24, printed p. 14)
- [ ] One answer is correct and it matches the cited text
- [ ] Prompt, options and explanation are accurate and not misleading
- [ ] The citation (Article, page) is right
- Decision (approved / rejected / changes_requested):
- Correction requested (if any):
- Notes:
- Reviewer email:
- Reviewed at (UTC):

## After review (not authorized yet)

- Learn: decisions go into the ledger file named above, then the existing tools run (see `docs/content-review/demo-runbook.md`, "Content prerequisites").
- Quiz: decisions go, one JSON line each, into `backend/data/processed/reviews/quiz_questions.jsonl` (format in `backend/scripts/quiz/ledger.py`): a `question` decision for each question, then a `quiz` decision to publish, bound to the quiz's `membership_sha256` (printed by `python -m scripts.validate_quiz_candidates`, which is not yet wired into CI). The quiz tooling is implemented but uncommitted. A requested correction produces a new candidate record with a new `review_sha256`, reviewed again; a decision that was never applied can be withdrawn by deleting its line.
