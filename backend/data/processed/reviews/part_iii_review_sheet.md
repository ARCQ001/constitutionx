# Part III review sheet

Generated from the committed extraction (`backend/data/processed/part_iii_articles.jsonl`,
SHA-256 `5e3c6ee9b2fbbc95886861a4f14d26549adea613a43e0b019c59cf5900a3a882`) of the approved PDF (SHA-256 `4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b`). Nothing on this sheet is a
decision: every Article below is an unreviewed draft (ADR 0012 A5, OA16).

For each Article, compare the text with the printed page named, then add one line to
`backend/data/processed/reviews/part_iii.jsonl` — the template below it, with every `<…>`
replaced and each check set to `true` only if you confirmed it. An approval needs all three.
Notes are required either way.

Text form (REQ-CNT-010): one printed clause, proviso or Explanation per line; `_…_` marks
print in italics; `[^n]` marks a footnote or amendment marker, and the notes follow `---`.
Nothing has been corrected: spelling, punctuation and numbering are as printed.

## Article 12 — Definition

- Printed page(s): 6 (PDF 37)
- Status in the source: in force
- Text SHA-256: `330ca6eed27763e7f1c52b229d2bd41fddeb2344e2f9ef46afd8e1a2310d6082`

```text
12. Definition.—In this Part, unless the context otherwise requires, “the State” includes the Government and Parliament of India and the Government and the Legislature of each of the States and all local or other authorities within the territory of India or under the control of the Government of India.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "12", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [6, 6], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "330ca6eed27763e7f1c52b229d2bd41fddeb2344e2f9ef46afd8e1a2310d6082"}
```

## Article 13 — Laws inconsistent with or in derogation of the fundamental rights

- Printed page(s): 6 (PDF 37)
- Status in the source: in force
- Text SHA-256: `9f3c7c6cde4fab80230aa9aa8b6d1fc737bb2792a096f8bdaa1a946338c19b4f`

```text
13. Laws inconsistent with or in derogation of the fundamental rights.—(1) All laws in force in the territory of India immediately before the commencement of this Constitution, in so far as they are inconsistent with the provisions of this Part, shall, to the extent of such inconsistency, be void.
(2) The State shall not make any law which takes away or abridges the rights conferred by this Part and any law made in contravention of this clause shall, to the extent of the contravention, be void.
(3) In this article, unless the context otherwise requires,—
(a) “law” includes any Ordinance, order, bye-law, rule, regulation, notification, custom or usage having in the territory of India the force of law;
(b) “laws in force” includes laws passed or made by a Legislature or other competent authority in the territory of India before the commencement of this Constitution and not previously repealed, notwithstanding that any such law or any part thereof may not be then in operation either at all or in particular areas.
[^1][(4) Nothing in this article shall apply to any amendment of this Constitution made under article 368.]
---
[^1]: Ins. by the Constitution (Twenty-fourth Amendment) Act, 1971, s. 2 (w.e.f. 5-11-1971).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "13", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [6, 6], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "9f3c7c6cde4fab80230aa9aa8b6d1fc737bb2792a096f8bdaa1a946338c19b4f"}
```

## Article 14 — Equality before law

- Printed page(s): 6 (PDF 37)
- Status in the source: in force
- Text SHA-256: `eba28fd258b60ba34d2d63648e6be4709029a77df1bd32bc7c851308781fa4b3`

```text
14. Equality before law.—The State shall not deny to any person equality before the law or the equal protection of the laws within the territory of India.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "14", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [6, 6], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "eba28fd258b60ba34d2d63648e6be4709029a77df1bd32bc7c851308781fa4b3"}
```

## Article 15 — Prohibition of discrimination on grounds of religion, race, caste, sex or place of birth

- Printed page(s): 6–8 (PDF 37–39)
- Status in the source: in force
- Text SHA-256: `8f6f8a34f3fada681adba5bc9514ff41751488ac317561c02e00ecc9d5cd456d`

```text
15. Prohibition of discrimination on grounds of religion, race, caste, sex or place of birth.—(1) The State shall not discriminate against any citizen on grounds only of religion, race, caste, sex, place of birth or any of them.
(2) No citizen shall, on grounds only of religion, race, caste, sex, place of birth or any of them, be subject to any disability, liability, restriction or condition with regard to—
(a) access to shops, public restaurants, hotels and places of public entertainment; or
(b) the use of wells, tanks, bathing ghats, roads and places of public resort maintained wholly or partly out of State funds or dedicated to the use of the general public.
(3) Nothing in this article shall prevent the State from making any special provision for women and children.
[^1][(4) Nothing in this article or in clause (2) of article 29 shall prevent the State from making any special provision for the advancement of any socially and educationally backward classes of citizens or for the Scheduled Castes and the Scheduled Tribes.]
[^2][(5) Nothing in this article or in sub-clause (_g_) of clause (1) of article 19 shall prevent the State from making any special provision, by law, for the advancement of any socially and educationally backward classes of citizens or for the Scheduled Castes or the Scheduled Tribes in so far as such special provisions relate to their admission to educational institutions including private educational institutions, whether aided or unaided by the State, other than the minority educational institutions referred to in clause (1) of article 30.]
[^3][(6) Nothing in this article or sub-clause (_g_) of clause (1) of article 19 or clause (2) of article 29 shall prevent the State from making,—
_(a)_ any special provision for the advancement of any economically weaker sections of citizens other than the classes mentioned in clauses (4) and (5); and
_(b)_ any special provision for the advancement of any economically weaker sections of citizens other than the classes mentioned in clauses (4) and (5) in so far as such special provisions relate to their admission to educational institutions including private educational institutions, whether aided or unaided by the State, other than the minority educational institutions referred to in clause (1) of article 30, which in the case of reservation would be in addition to the existing reservations and subject to a maximum of ten per cent. of the total seats in each category.
_Explanation_.—For the purposes of this article and article 16, "economically weaker sections" shall be such as may be notified by the State from time to time on the basis of family income and other indicators of economic disadvantage.]
---
[^1]: Added by the Constitution (First Amendment) Act, 1951, s. 2 (w.e.f. 18-6-1951).
[^2]: Ins. by the Constitution (Ninety-third Amendment) Act, 2005, s. 2 (w.e.f. 20-1-2006).
[^3]: Ins. by the Constitution (One Hundred and Third Amendment) Act, 2019, s. 2 (w.e.f. 14-1-2019).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "15", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [6, 8], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "8f6f8a34f3fada681adba5bc9514ff41751488ac317561c02e00ecc9d5cd456d"}
```

## Article 16 — Equality of opportunity in matters of public employment

- Printed page(s): 8–9 (PDF 39–40)
- Status in the source: in force
- Text SHA-256: `5768d10b9b75e90feb8967d38725021aba6391ec8a45e8b5e42a4d4af5ddd067`

```text
16. Equality of opportunity in matters of public employment.—(1) There shall be equality of opportunity for all citizens in matters relating to employment or appointment to any office under the State.
(2) No citizen shall, on grounds only of religion, race, caste, sex, descent, place of birth, residence or any of them, be ineligible for, or discriminated against in respect of, any employment or office under the State.
(3) Nothing in this article shall prevent Parliament from making any law prescribing, in regard to a class or classes of employment or appointment to an office [^1][under the Government of, or any local or other authority within, a State or Union territory, any requirement as to residence within that State or Union territory] prior to such employment or appointment.
(4) Nothing in this article shall prevent the State from making any provision for the reservation of appointments or posts in favour of any backward class of citizens which, in the opinion of the State, is not adequately represented in the services under the State.
[^2][(4A) Nothing in this article shall prevent the State from making any provision for reservation [^3][in matters of promotion, with consequential seniority, to any class] or classes of posts in the services under the State in favour of the Scheduled Castes and the Scheduled Tribes which, in the opinion of the State, are not adequately represented in the services under the State.]
[^4][(4B) Nothing in this article shall prevent the State from considering any unfilled vacancies of a year which are reserved for being filled up in that year in accordance with any provision for reservation made under clause (4) or clause (4A) as a separate class of vacancies to be filled up in any succeeding year or years and such class of vacancies shall not be considered together with the vacancies of the year in which they are being filled up for determining the ceiling of fifty per cent. reservation on total number of vacancies of that year.]
(5) Nothing in this article shall affect the operation of any law which provides that the incumbent of an office in connection with the affairs of any religious or denominational institution or any member of the governing body thereof shall be a person professing a particular religion or belonging to a particular denomination.
[^5][(6) Nothing in this article shall prevent the State from making any provision for the reservation of appointments or posts in favour of any economically weaker sections of citizens other than the classes mentioned in clause (4), in addition to the existing reservation and subject to a maximum of ten per cent. of the posts in each category.]
---
[^1]: Subs. by the Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch., for "under any State specified in the First Schedule or any local or other authority within its territory, any requirement as to residence within that State" (w.e.f. 1-11-1956).
[^2]: Ins. by the Constitution (Seventy-seventh Amendment) Act, 1995, s. 2 (w.e.f. 17-6-1995).
[^3]: Subs. by the Constitution (Eighty-fifth Amendment) Act, 2001, s. 2, for certain words (retrospectively) (w.e.f. 17-6-1995).
[^4]: Ins. by the Constitution (Eighty-first Amendment) Act, 2000, s. 2 (w.e.f. 9-6-2000).
[^5]: Ins. by the Constitution (One Hundred and Third Amendment) Act, 2019, s. 3 (w.e.f. 14-1-2019).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "16", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [8, 9], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "5768d10b9b75e90feb8967d38725021aba6391ec8a45e8b5e42a4d4af5ddd067"}
```

## Article 17 — Abolition of Untouchability

- Printed page(s): 9 (PDF 40)
- Status in the source: in force
- Text SHA-256: `05d79008a95b948c7b4442031f6b56ff4553f6f26235d90e08d82e5928b2f300`

```text
17. Abolition of Untouchability.—“Untouchability” is abolished and its practice in any form is forbidden. The enforcement of any disability arising out of “Untouchability” shall be an offence punishable in accordance with law.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "17", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [9, 9], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "05d79008a95b948c7b4442031f6b56ff4553f6f26235d90e08d82e5928b2f300"}
```

## Article 18 — Abolition of titles

- Printed page(s): 9 (PDF 40)
- Status in the source: in force
- Text SHA-256: `045fd43d1c5387d5e3993f03775a0ea802734f6db09f9bb3b1dfe41036546c84`

```text
18. Abolition of titles.—(1) No title, not being a military or academic distinction, shall be conferred by the State.
(2) No citizen of India shall accept any title from any foreign State.
(3) No person who is not a citizen of India shall, while he holds any office of profit or trust under the State, accept without the consent of the President any title from any foreign State.
(4) No person holding any office of profit or trust under the State shall, without the consent of the President, accept any present, emolument, or office of any kind from or under any foreign State.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "18", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [9, 9], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "045fd43d1c5387d5e3993f03775a0ea802734f6db09f9bb3b1dfe41036546c84"}
```

## Article 19 — Protection of certain rights regarding freedom of speech, etc

- Printed page(s): 9–11 (PDF 40–42)
- Status in the source: in force
- Text SHA-256: `306b01147a0feb79890cbbf767214aec6fcb38570a061bc22f60e0fdfbb8192c`
- Flagged by the extraction: no_space_before_digit (context:  omitted by s.2, _ibid_)
- Flagged by the extraction: note_cites_ibid

```text
19. Protection of certain rights regarding freedom of speech, etc.—(1) All citizens shall have the right—
(a) to freedom of speech and expression;
(b) to assemble peaceably and without arms;
(c) to form associations or unions [^1][or co-operative societies];
(d) to move freely throughout the territory of India;
(e) to reside and settle in any part of the territory of India; [^2][and]
[^3][(_f_)* * * * *]
(_g_) to practise any profession, or to carry on any occupation, trade or business.
[^4][(2) Nothing in sub-clause (_a_) of clause (1) shall affect the operation of any existing law, or prevent the State from making any law, in so far as such law imposes reasonable restrictions on the exercise of the right conferred by the said sub-clause in the interests of [^5][the sovereignty and integrity of India], the security of the State, friendly relations with foreign States, public order, decency or morality, or in relation to contempt of court, defamation or incitement to an offence.]
(3) Nothing in sub-clause (_b_) of the said clause shall affect the operation of any existing law in so far as it imposes, or prevent the State from making any law imposing, in the interests of [^5][the sovereignty and integrity of India or] public order, reasonable restrictions on the exercise of the right conferred by the said sub-clause.
(4) Nothing in sub-clause (_c_) of the said clause shall affect the operation of any existing law in so far as it imposes, or prevent the State from making any law imposing, in the interests of [^5][the sovereignty and integrity of India or] public order or morality, reasonable restrictions on the exercise of the right conferred by the said sub-clause.
(5) Nothing in [^6][sub-clauses (_d_) and (_e_)] of the said clause shall affect the operation of any existing law in so far as it imposes, or prevent the State from making any law imposing, reasonable restrictions on the exercise of any of the rights conferred by the said sub-clauses either in the interests of the general public or for the protection of the interests of any Scheduled Tribe.
(6) Nothing in sub-clause (_g_) of the said clause shall affect the operation of any existing law in so far as it imposes, or prevent the State from making any law imposing, in the interests of the general public, reasonable restrictions on the exercise of the right conferred by the said sub-clause, and, in particular, [^7][nothing in the said sub-clause shall affect the operation of any existing law in so far as it relates to, or prevent the State from making any law relating to,—
(i) the professional or technical qualifications necessary for practising any profession or carrying on any occupation, trade or business; or
(ii) the carrying on by the State, or by a corporation owned or controlled by the State, of any trade, business, industry or service, whether to the exclusion, complete or partial, of citizens or otherwise.]
---
[^1]: Ins. by the Constitution (Ninety-seventh Amendment) Act, 2011, s. 2 (w.e.f. 8-2-2012).
[^2]: Ins. by the Constitution (Forty-fourth Amendment) Act, 1978, s. 2 (w.e.f. 20-6-1979).
[^3]: Sub-clause (_f_) omitted by s.2, _ibid_. (w.e.f. 20-6-1979).
[^4]: Subs. by the Constitution (First Amendment) Act, 1951, s. 3, for cl. (2) (with retrospective effect).
[^5]: Ins. by the Constitution (Sixteenth Amendment) Act, 1963, s. 2 (w.e.f. 5-10-1963).
[^6]: Subs. by the Constitution (Forty-fourth Amendment) Act, 1978, s. 2, for "sub-clauses (_d_), (_e_) and (_f_)" (w.e.f. 20-6-1979).
[^7]: Subs. by the Constitution (First Amendment) Act, 1951, s. 3, for certain words (w.e.f. 18-6-1951).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "19", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [9, 11], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "306b01147a0feb79890cbbf767214aec6fcb38570a061bc22f60e0fdfbb8192c"}
```

## Article 20 — Protection in respect of conviction for offences

- Printed page(s): 11 (PDF 42)
- Status in the source: in force
- Text SHA-256: `20f34a4c65b259959b10b67d7044462a2a1850bff1636ab94ebb7ca6abd44460`

```text
20. Protection in respect of conviction for offences.—(1) No person shall be convicted of any offence except for violation of a law in force at the time of the commission of the Act charged as an offence, nor be subjected to a penalty greater than that which might have been inflicted under the law in force at the time of the commission of the offence.
(2) No person shall be prosecuted and punished for the same offence more than once.
(3) No person accused of any offence shall be compelled to be a witness against himself.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "20", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [11, 11], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "20f34a4c65b259959b10b67d7044462a2a1850bff1636ab94ebb7ca6abd44460"}
```

## Article 21 — Protection of life and personal liberty

- Printed page(s): 11 (PDF 42)
- Status in the source: in force
- Text SHA-256: `dd9bbbe29e452c79256a9a745a721a28fd9149bff255bd0f5ffce50199a2c02b`

```text
21. Protection of life and personal liberty.—No person shall be deprived of his life or personal liberty except according to procedure established by law.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "21", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [11, 11], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "dd9bbbe29e452c79256a9a745a721a28fd9149bff255bd0f5ffce50199a2c02b"}
```

## Article 21A — Right to education

- Printed page(s): 11 (PDF 42)
- Status in the source: in force
- Text SHA-256: `df6e450fb88a89a876d8ed9f714218d29a5f2fedb3553fdf4e50a44b1d7acf7b`

```text
[^1][21A. Right to education.—The State shall provide free and compulsory education to all children of the age of six to fourteen years in such manner as the State may, by law, determine.]
---
[^1]: Ins. by the Constitution (Eighty-sixth Amendment) Act, 2002, s. 2 (w.e.f. 1-4-2010).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "21A", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [11, 11], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "df6e450fb88a89a876d8ed9f714218d29a5f2fedb3553fdf4e50a44b1d7acf7b"}
```

## Article 22 — Protection against arrest and detention in certain cases

- Printed page(s): 11–13 (PDF 42–44)
- Status in the source: in force
- Text SHA-256: `03f856e7852ddedf1980a802aea025faa1a87b3dccab1e971b5fbd2b96a59869`
- Flagged by the extraction: note_cites_ibid

```text
22. Protection against arrest and detention in certain cases.—(1) No person who is arrested shall be detained in custody without being informed, as soon as may be, of the grounds for such arrest nor shall he be denied the right to consult, and to be defended by, a legal practitioner of his choice.
(2) Every person who is arrested and detained in custody shall be produced before the nearest magistrate within a period of twenty-four hours of such arrest excluding the time necessary for the journey from the place of arrest to the court of the magistrate and no such person shall be detained in custody beyond the said period without the authority of a magistrate.
(3) Nothing in clauses (1) and (2) shall apply—
(a) to any person who for the time being is an enemy alien; or
(b) to any person who is arrested or detained under any law providing for preventive detention.
[^1](4) No law providing for preventive detention shall authorise the detention of a person for a longer period than three months unless—
(a) an Advisory Board consisting of persons who are, or have been, or are qualified to be appointed as, Judges of a High Court has reported before the expiration of the said period of three months that there is in its opinion sufficient cause for such detention:
Provided that nothing in this sub-clause shall authorise the detention of any person beyond the maximum period prescribed by any law made by Parliament under sub-clause (_b_) of clause (7); or
(b) such person is detained in accordance with the provisions of any law made by Parliament under sub-clauses (_a_) and (_b_) of clause (7).
(5) When any person is detained in pursuance of an order made under any law providing for preventive detention, the authority making the order shall, as soon as may be, communicate to such person the grounds on which the order has been made and shall afford him the earliest opportunity of making a representation against the order.
(6) Nothing in clause (5) shall require the authority making any such order as is referred to in that clause to disclose facts which such authority considers to be against the public interest to disclose.
(7) Parliament may by law prescribe—
[^2](_a_) the circumstances under which, and the class or classes of cases in which, a person may be detained for a period longer than three months under any law providing for preventive detention without obtaining the opinion of an Advisory Board in accordance with the provisions of sub-clause (_a_) of clause (4);
[^3](_b_) the maximum period for which any person may in any class or classes of cases be detained under any law providing for preventive detention; and
[^4](_c_) the procedure to be followed by an Advisory Board in an inquiry under [^5]sub-clause (_a_) of clause (4).
---
[^1]: Cl. (4) shall stand substituted by the Constitution (Forty-fourth Amendment) Act, 1978, s. 3 (date yet to be notified) as—"(4) No law providing for preventive detention shall authorise the detention of a person for a longer period than two months unless an Advisory Board constituted in accordance with the recommendations of the Chief Justice of the appropriate High Court has reported before the expiration of the said period of two months that there is in its opinion sufficient cause for such detention: Provided that an Advisory Board shall consist of a Chairman and not less than two other members, and the Chairman shall be a serving Judge of the appropriate High Court and the other members shall be serving or retired Judges of any High Court : Provided further that nothing in this clause shall authorise the detention of any person beyond the maximum period prescribed by any law made by Parliament under sub-clause (_a_) of clause (7). _Explanation_.—In this clause, "appropriate High Court" means,—(i) in the case of the detention of a person in pursuance of an order of detention made by the Government of India or an officer or authority subordinate to that Government, the High Court for the Union territory of Dehli; (ii) in the case of the detention of a person in pursuance of an order of detention made by the Government of any State (other than a Union territory), the High Court for that State; and (iii) in the case of the detention of a person in pursuance of an order of detention made by the administrator of a Union territory or an officer or authority subordinate to such administrator, such High Court as may be specified by or under any law made by Parliament in this behalf.".
[^2]: Sub-clause (_a_) shall stand omitted by the Constitution (Forty-fourth Amendment) Act, 1978, s. 3(b)(i) (date to be notified).
[^3]: Sub-clause (_b_) shall stand re-lettered as sub-clause (a) by s. 3(b)(ii), _ibid._ (date to be notified).
[^4]: Sub-clause (_c_) shall stand re-lettered as sub-clause (b) by s. 3(b)(iii), _ibid_. (date to be notified).
[^5]: Sub-clause (_a_) of clause (4) shall stand substituted as "clause (4)" by s. 3(b)(iii), _ibid_. (date to be notified).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "22", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [11, 13], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "03f856e7852ddedf1980a802aea025faa1a87b3dccab1e971b5fbd2b96a59869"}
```

## Article 23 — Prohibition of traffic in human beings and forced labour

- Printed page(s): 14 (PDF 45)
- Status in the source: in force
- Text SHA-256: `a2c2985b7d864383e5ebf0e3a59b7ffbe4e63d33892fd6461443db1ced4bfd38`

```text
23. Prohibition of traffic in human beings and forced labour.—(1) Traffic in human beings and _begar_ and other similar forms of forced labour are prohibited and any contravention of this provision shall be an offence punishable in accordance with law.
(2) Nothing in this article shall prevent the State from imposing compulsory service for public purposes, and in imposing such service the State shall not make any discrimination on grounds only of religion, race, caste or class or any of them.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "23", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [14, 14], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "a2c2985b7d864383e5ebf0e3a59b7ffbe4e63d33892fd6461443db1ced4bfd38"}
```

## Article 24 — Prohibition of employment of children in factories, etc

- Printed page(s): 14 (PDF 45)
- Status in the source: in force
- Text SHA-256: `ca89bbe303a72c95f08c956dc24d29c635aba808fe92315d6b143b4334e84ef7`

```text
24. Prohibition of employment of children in factories, etc.—No child below the age of fourteen years shall be employed to work in any factory or mine or engaged in any other hazardous employment.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "24", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [14, 14], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "ca89bbe303a72c95f08c956dc24d29c635aba808fe92315d6b143b4334e84ef7"}
```

## Article 25 — Freedom of conscience and free profession, practice and propagation of religion

- Printed page(s): 14 (PDF 45)
- Status in the source: in force
- Text SHA-256: `441129fca2f25b2a38959a311c4a8ec894d57afc5756af214f132b3430a99360`

```text
25. Freedom of conscience and free profession, practice and propagation of religion.—(1) Subject to public order, morality and health and to the other provisions of this Part, all persons are equally entitled to freedom of conscience and the right freely to profess, practice and propagate religion.
(2) Nothing in this article shall affect the operation of any existing law or prevent the State from making any law—
(a) regulating or restricting any economic, financial, political or other secular activity which may be associated with religious practice;
(b) providing for social welfare and reform or the throwing open of Hindu religious institutions of a public character to all classes and sections of Hindus.
_Explanation I.—_The wearing and carrying of _kirpans_ shall be deemed to be included in the profession of the Sikh religion.
_Explanation II.—_In sub-clause (_b_) of clause (2), the reference to Hindus shall be construed as including a reference to persons professing the Sikh, Jaina or Buddhist religion, and the reference to Hindu religious institutions shall be construed accordingly.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "25", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [14, 14], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "441129fca2f25b2a38959a311c4a8ec894d57afc5756af214f132b3430a99360"}
```

## Article 26 — Freedom to manage religious affairs

- Printed page(s): 14–15 (PDF 45–46)
- Status in the source: in force
- Text SHA-256: `a273a763138caef7c6b29400ea6a9b4e2ce493183ddab8e98635e213a1f4a8f0`

```text
26. Freedom to manage religious affairs.—Subject to public order, morality and health, every religious denomination or any section thereof shall have the right—
(a) to establish and maintain institutions for religious and charitable purposes;
(b) to manage its own affairs in matters of religion;
(c) to own and acquire movable and immovable property; and
(d) to administer such property in accordance with law.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "26", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [14, 15], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "a273a763138caef7c6b29400ea6a9b4e2ce493183ddab8e98635e213a1f4a8f0"}
```

## Article 27 — Freedom as to payment of taxes for promotion of any particular religion

- Printed page(s): 15 (PDF 46)
- Status in the source: in force
- Text SHA-256: `c79b05e2871fa5a72b11b9d6ef2bf72ddde5091a8dc79e7e80725d54fd08adcb`

```text
27. Freedom as to payment of taxes for promotion of any particular religion.—No person shall be compelled to pay any taxes, the proceeds of which are specifically appropriated in payment of expenses for the promotion or maintenance of any particular religion or religious denomination.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "27", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [15, 15], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "c79b05e2871fa5a72b11b9d6ef2bf72ddde5091a8dc79e7e80725d54fd08adcb"}
```

## Article 28 — Freedom as to attendance at religious instruction or religious worship in certain educational institutions

- Printed page(s): 15 (PDF 46)
- Status in the source: in force
- Text SHA-256: `cee87db6bdc13969bfef34d0091060da8c4ec5a0df724a32da18f96bd9cd595d`

```text
28. Freedom as to attendance at religious instruction or religious worship in certain educational institutions.—(1) No religious instruction shall be provided in any educational institution wholly maintained out of State funds.
(2) Nothing in clause (1) shall apply to an educational institution which is administered by the State but has been established under any endowment or trust which requires that religious instruction shall be imparted in such institution.
(3) No person attending any educational institution recognised by the State or receiving aid out of State funds shall be required to take part in any religious instruction that may be imparted in such institution or to attend any religious worship that may be conducted in such institution or in any premises attached thereto unless such person or, if such person is a minor, his guardian has given his consent thereto.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "28", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [15, 15], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "cee87db6bdc13969bfef34d0091060da8c4ec5a0df724a32da18f96bd9cd595d"}
```

## Article 29 — Protection of interests of minorities

- Printed page(s): 15 (PDF 46)
- Status in the source: in force
- Text SHA-256: `98a12e911e7732c98c719ff819ac744107dd7efafe106aa6ae8282f0d6bb233f`

```text
29. Protection of interests of minorities.—(1) Any section of the citizens residing in the territory of India or any part thereof having a distinct language, script or culture of its own shall have the right to conserve the same.
(2) No citizen shall be denied admission into any educational institution maintained by the State or receiving aid out of State funds on grounds only of religion, race, caste, language or any of them.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "29", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [15, 15], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "98a12e911e7732c98c719ff819ac744107dd7efafe106aa6ae8282f0d6bb233f"}
```

## Article 30 — Right of minorities to establish and administer educational institutions

- Printed page(s): 15–16 (PDF 46–47)
- Status in the source: in force
- Text SHA-256: `45463225f7ce2e3ebb2fbf8fb8b0268367a90fbc7935e1d2e4cab3103e6947aa`

```text
30. Right of minorities to establish and administer educational institutions.—(1) All minorities, whether based on religion or language, shall have the right to establish and administer educational institutions of their choice.
[^1][(1A) In making any law providing for the compulsory acquisition of any property of an educational institution established and administered by a minority, referred to in clause (1), the State shall ensure that the amount fixed by or determined under such law for the acquisition of such property is such as would not restrict or abrogate the right guaranteed under that clause.]
(2) The State shall not, in granting aid to educational institutions, discriminate against any educational institution on the ground that it is under the management of a minority, whether based on religion or language.
---
[^1]: Ins. by the Constitution (Forty-fourth Amendment) Act, 1978, s. 4 (w.e.f. 20-6-1979).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "30", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [15, 16], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "45463225f7ce2e3ebb2fbf8fb8b0268367a90fbc7935e1d2e4cab3103e6947aa"}
```

## Article 31 — Compulsory acquisition of property —Omitted.

- Printed page(s): 16 (PDF 47)
- Status in the source: omitted Article — title from the contents
- Text SHA-256: `3bbe50c0a02984a151ad40729d33652b5b3547880a9e441a2f3315bb89fc75cf`

```text
31. [_Compulsory acquisition of property._]._—Omitted by the Constitution_ (_Forty-fourth Amendment_) _Act,_ 1978, s. 6 (_w.e.f._ 20-6-1979).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "31", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [16, 16], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "3bbe50c0a02984a151ad40729d33652b5b3547880a9e441a2f3315bb89fc75cf"}
```

## Article 31A — Saving of laws providing for acquisition of estates, etc

- Printed page(s): 16–18 (PDF 47–49)
- Status in the source: in force
- Text SHA-256: `3d10fc0385b30362ebdec6db2685161173e3248fe39fd7391b7b704d79938548`
- Flagged by the extraction: title_differs_from_contents (body: Saving of laws providing for acquisition of estates, etc, contents: Saving of Laws providing for acquisition of estates, etc.)
- Flagged by the extraction: hyphen_line_join (joined: tenure-holder,)
- Flagged by the extraction: no_space_before_digit (context: ]: Subs. by s.2(ii), _i)
- Flagged by the extraction: note_cites_ibid

```text
[^1][31A. Saving of laws providing for acquisition of estates, etc.—[^2][(1) Notwithstanding anything contained in article 13, no law providing for—
(a) the acquisition by the State of any estate or of any rights therein or the extinguishment or modification of any such rights; or
(b) the taking over of the management of any property by the State for a limited period either in the public interest or in order to secure the proper management of the property; or
(c) the amalgamation of two or more corporations either in the public interest or in order to secure the proper management of any of the corporations; or
(d) the extinguishment or modification of any rights of managing agents, secretaries and treasurers, managing directors, directors or managers of corporations, or of any voting rights of shareholders thereof; or
(e) the extinguishment or modification of any rights accruing by virtue of any agreement, lease or licence for the purpose of searching for, or winning, any mineral or mineral oil, or the premature termination or cancellation of any such agreement, lease or licence,
shall be deemed to be void on the ground that it is inconsistent with, or takes away or abridges any of the rights conferred by [^3][article 14 or article 19]:
Provided that where such law is a law made by the Legislature of a State, the provisions of this article shall not apply thereto unless such law, having been reserved for the consideration of the President, has received his assent:]
[^4][Provided further that where any law makes any provision for the acquisition by the State of any estate and where any land comprised therein is held by a person under his personal cultivation, it shall not be lawful for the State to acquire any portion of such land as is within the ceiling limit applicable to him under any law for the time being in force or any building or structure standing thereon or appurtenant thereto, unless the law relating to the acquisition of such land, building or structure, provides for payment of compensation at a rate which shall not be less than the market value thereof.]
(2) In this article,—
[^5][(_a_) the expression “estate” shall, in relation to any local area, have the same meaning as that expression or its local equivalent has in the existing law relating to land tenures in force in that area and shall also include—
(i) any _jagir_, _inam_ or _muafi_ or other similar grant and in the States of [^6][Tamil Nadu] and Kerala, any _janmam_ right;
(ii) any land held under ryotwari settlement;
(iii) any land held or let for purposes of agriculture or for purposes ancillary thereto, including waste land, forest land, land for pasture or sites of buildings and other structures occupied by cultivators of land, agricultural labourers and village artisans;]
(_b_) the expression “rights”, in relation to an estate, shall include any rights vesting in a proprietor, sub-proprietor, under-proprietor, tenure-holder, [^7][_raiyat, under-raiyat_] or other intermediary and any rights or privileges in respect of land revenue.]
---
[^1]: Ins. by the Constitution (First Amendment) Act, 1951, s. 4, (with retrospective effect).
[^2]: Subs. by the Constitution (Fourth Amendment) Act, 1955, s. 3, for cl. (1) (with retrospective effect).
[^3]: Subs. by the Constitution (Forty-fourth Amendment) Act, 1978, s. 7, for "article 14, article 19 or article 31" (w.e.f. 20-6-1979).
[^4]: Ins. by the Constitution (Seventeenth Amendment) Act, 1964, s. 2(i) (w.e.f. 20-6-1964).
[^5]: Subs. by s.2(ii), _ibid_., for sub-clause (_a_) (with retrospective effect).
[^6]: Subs. by the Madras State (Alteration of Name) Act, 1968 (53 of 1968), s. 4, for "Madras" (w.e.f. 14-1-1969).
[^7]: Ins. by the Constitution (Fourth Amendment) Act, 1955, s. 3 (with retrospective effect).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "31A", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [16, 18], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "3d10fc0385b30362ebdec6db2685161173e3248fe39fd7391b7b704d79938548"}
```

## Article 31B — Validation of certain Acts and Regulations

- Printed page(s): 18 (PDF 49)
- Status in the source: in force
- Text SHA-256: `5696c54ad49cefd050815f910bc06a017a2d6bc72a3b42cc76002dc7544aa105`

```text
[^1][31B. Validation of certain Acts and Regulations.—Without prejudice to the generality of the provisions contained in article 31A, none of the Acts and Regulations specified in the Ninth Schedule nor any of the provisions thereof shall be deemed to be void, or ever to have become void, on the ground that such Act, Regulation or provision is inconsistent with, or takes away or abridges any of the rights conferred by, any provisions of this Part, and notwithstanding any judgment, decree or order of any court or Tribunal to the contrary, each of the said Acts and Regulations shall, subject to the power of any competent Legislature to repeal or amend it, continue in force.]
---
[^1]: Ins. by the Constitution (First Amendment) Act, 1951, s. 5 (w.e.f. 18-6-1951).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "31B", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [18, 18], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "5696c54ad49cefd050815f910bc06a017a2d6bc72a3b42cc76002dc7544aa105"}
```

## Article 31C — Saving of laws giving effect to certain directive principles

- Printed page(s): 18 (PDF 49)
- Status in the source: in force
- Text SHA-256: `28712d0d1b5f4e25081ffdb5d5617e4d2b2552ad78e385899bc1580cbba7751b`

```text
[^1][31C. Saving of laws giving effect to certain directive principles.—Notwithstanding anything contained in article 13, no law giving effect to the policy of the State towards securing [^2][all or any of the principles laid down in Part IV] shall be deemed to be void on the ground that it is inconsistent with, or takes away or abridges any of the rights conferred by [^3][article 14 or article 19;] [^4][_and no law containing a declaration that it is for giving effect to such policy shall be called in question in any court on the ground that it does not give effect to such policy_]:
Provided that where such law is made by the Legislature of a State, the provisions of this article shall not apply thereto unless such law, having been reserved for the consideration of the President, has received his assent.]
---
[^1]: Ins. by the Constitution (Twenty-fifth Amendment) Act, 1971, s. 3 (w.e.f. 20-4-1972).
[^2]: Subs. by the Constitution (Forty-second Amendment) Act, 1976, s. 4, for “the principles specified in clause (_b_) or clause (_c_) of article 39” (w.e.f. 3-1-1977). Section 4 has been declared invalid by the Supreme Court in _Minerva Mills Ltd. and Others Vs Union of India and Others,_ AIR 1980 SC 1789.
[^3]: Subs. by the Constitution (Forty-fourth Amendment) Act, 1978, s. 8, for “article 14, article 19 or article 31” (w.e.f. 20-6-1979).
[^4]: The words in italics struck down by the Supreme Court in _Kesavananda Bharati vs. State of Kerala,_ AIR 1973, SC 1461.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "31C", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [18, 18], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "28712d0d1b5f4e25081ffdb5d5617e4d2b2552ad78e385899bc1580cbba7751b"}
```

## Article 31D — Saving of laws in respect of anti-national activities.—Omitted.

- Printed page(s): 18 (PDF 49)
- Status in the source: omitted Article — title from the contents
- Text SHA-256: `c02381710ed8e176cba344ebb18d070fc381f4f99139c8c347a5459df21cdc8d`
- Flagged by the extraction: no_space_before_digit (context: ndment_) _Act,_1977_, s_)
- Flagged by the extraction: no_space_before_digit (context: s_. 2 (_w.e.f._13-4-1978)

```text
[^1]31D. [_Saving of laws in respect of anti-national activities._]._—Omitted by the Constitution_ (_Forty-third Amendment_) _Act,_1977_, s_. 2 (_w.e.f._13-4-1978).
---
[^1]: Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 5 (w.e.f. 03-01-1977).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "31D", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [18, 18], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "c02381710ed8e176cba344ebb18d070fc381f4f99139c8c347a5459df21cdc8d"}
```

## Article 32 — Remedies for enforcement of rights conferred by this Part

- Printed page(s): 19 (PDF 50)
- Status in the source: in force
- Text SHA-256: `f224ec24a387dce7afd7a3e0587b15c07c2817cf737ec181eeb4633417779c68`

```text
32. Remedies for enforcement of rights conferred by this Part.—(1) The right to move the Supreme Court by appropriate proceedings for the enforcement of the rights conferred by this Part is guaranteed.
(2) The Supreme Court shall have power to issue directions or orders or writs, including writs in the nature of _habeas corpus, mandamus,_ prohibition, _quo warranto_ and _certiorari,_ whichever may be appropriate, for the enforcement of any of the rights conferred by this Part.
(3) Without prejudice to the powers conferred on the Supreme Court by clauses (1) and (2), Parliament may by law empower any other court to exercise within the local limits of its jurisdiction all or any of the powers exercisable by the Supreme Court under clause (2).
(4) The right guaranteed by this article shall not be suspended except as otherwise provided for by this Constitution.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "32", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [19, 19], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "f224ec24a387dce7afd7a3e0587b15c07c2817cf737ec181eeb4633417779c68"}
```

## Article 32A — Constitutional validity of State laws not to be considered in proceedings under article 32.—Omitted.

- Printed page(s): 19 (PDF 50)
- Status in the source: omitted Article — title from the contents
- Text SHA-256: `f24fad2f4a6b4acb1d9bec7ba13f5253b85197e2f5e8c52bc18782ff07a990bb`

```text
[^1]32A. [_Constitutional validity of State laws not to be considered in proceedings under article_ 32.]._—Omitted by the Constitution_ (_Forty-third Amendment_) _Act,_ 1977, _s._ 3 (_w.e.f._ 13-4-1978).
---
[^1]: Ins. by the Constitution (Forty-second Amendment) Act, 1976, s. 6 (w.e.f. 1-2-1977).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "32A", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [19, 19], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "f24fad2f4a6b4acb1d9bec7ba13f5253b85197e2f5e8c52bc18782ff07a990bb"}
```

## Article 33 — Power of Parliament to modify the rights conferred by this Part in their application to Forces, etc

- Printed page(s): 19 (PDF 50)
- Status in the source: in force
- Text SHA-256: `32fb8f213f5732fe8557708a75a01e74fcbf9e5d31367c01af4f8235084ae2ec`

```text
[^1][33. Power of Parliament to modify the rights conferred by this Part in their application to Forces, etc.—Parliament may, by law, determine to what extent any of the rights conferred by this Part shall, in their application to,—
(a) the members of the Armed Forces; or
(b) the members of the Forces charged with the maintenance of public order; or
(c) persons employed in any bureau or other organisation established by the State for purposes of intelligence or counter intelligence; or
(d) person employed in, or in connection with, the telecommunication systems set up for the purposes of any Force, bureau or organisation referred to in clauses (_a_) to (_c_),
be restricted or abrogated so as to ensure the proper discharge of their duties and the maintenance of discipline among them.]
---
[^1]: Subs. by the Constitution (Fiftieth Amendment) Act, 1984, s. 2, for art. 33 (w.e.f. 11-9-1984).
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "33", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [19, 19], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "32fb8f213f5732fe8557708a75a01e74fcbf9e5d31367c01af4f8235084ae2ec"}
```

## Article 34 — Restriction on rights conferred by this Part while martial law is in force in any area

- Printed page(s): 20 (PDF 51)
- Status in the source: in force
- Text SHA-256: `8b533d10b78229f2981eb62bff3d242f02b7c26f611c158334f8ca9a9db1fcfc`

```text
34. Restriction on rights conferred by this Part while martial law is in force in any area.—Notwithstanding anything in the foregoing provisions of this Part, Parliament may by law indemnify any person in the service of the Union or of a State or any other person in respect of any act done by him in connection with the maintenance or restoration of order in any area within the territory of India where martial law was in force or validate any sentence passed, punishment inflicted, forfeiture ordered or other act done under martial law in such area.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "34", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [20, 20], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "8b533d10b78229f2981eb62bff3d242f02b7c26f611c158334f8ca9a9db1fcfc"}
```

## Article 35 — Legislation to give effect to the provisions of this Part

- Printed page(s): 20 (PDF 51)
- Status in the source: in force
- Text SHA-256: `ad86fe3686f41e4742796d289e8844059e255fccdbd0f4aeaa2bf1ea3a04584c`

```text
35. Legislation to give effect to the provisions of this Part.—Notwithstanding anything in this Constitution,—
(a) Parliament shall have, and the Legislature of a State shall not have, power to make laws—
(i) with respect to any of the matters which under clause (3) of article 16, clause (3) of article 32, article 33 and article 34 may be provided for by law made by Parliament; and
(ii) for prescribing punishment for those acts which are declared to be offences under this Part,
and Parliament shall, as soon as may be after the commencement of this Constitution, make laws for prescribing punishment for the acts referred to in sub-clause (_ii_);
(b) any law in force immediately before the commencement of this Constitution in the territory of India with respect to any of the matters referred to in sub-clause (_i_) of clause (_a_) or providing for punishment for any act referred to in sub-clause (_ii_) of that clause shall, subject to the terms thereof and to any adaptations and modifications that may be made therein under article 372, continue in force until altered or repealed or amended by Parliament.
_Explanation._—In this article, the expression "law in force'' has the same meaning as in article 372.
```

- [ ] The text matches the printed page, line for line
- [ ] The Article number and title are correct
- [ ] Nothing is added or left out (notes included)

Ledger line (template, not a decision):

```json
{"article": "35", "checks": {"matches_printed_text": "<true|false>", "nothing_added_or_left_out": "<true|false>", "number_and_title_correct": "<true|false>"}, "decision": "<approved|rejected>", "notes": "<what you compared, and anything wrong>", "printed_pages": [20, 20], "reviewed_at": "<YYYY-MM-DDTHH:MM:SSZ>", "reviewer_email": "<your app account email>", "source_sha256": "4c8e93689ec245e26db08e22b5ff3ad645c98736f0e5b7c8b6638acd7861f85b", "text_sha256": "ad86fe3686f41e4742796d289e8844059e255fccdbd0f4aeaa2bf1ea3a04584c"}
```
