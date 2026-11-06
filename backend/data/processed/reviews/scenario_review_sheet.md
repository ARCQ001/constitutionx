# Scenario Engine review sheet

Generated from `docs/content-review/scenario_candidates.json`. Review each scenario
with the cited pages of the approved PDF open (SHA-256 `4c8e93689ec245e2…`). Record a decision only in
`backend/data/processed/reviews/scenario.jsonl`; nothing here is a decision.

Each rule assesses a *possible* action on the user's facts; it is not a finding that
the action happened. Explanations are paraphrases; quotes are verbatim from the
committed extraction (checked by `validate`).

## Arrested and held at a police station (`scn-arrest-article-22`, version 2)

- review_sha256: `c54a28e53c6658984aa19f89b6c5bf2b46ca6148c3167797020a3ee4c60ad4cc`
- origin: ai_generated (drafted by the coding agent; the agent cannot approve it)
- Category / difficulty: arrest_and_detention / beginner
- Description: Describe an arrest. For three actions an officer might take, the Rule Engine shows what Article 22(1) or 22(2) says about each action on the facts you give; these are assessments of possible actions, not findings that anything happened. If Article 22(3) applies (an enemy alien, or arrest or detention under a preventive-detention law), clauses (1) and (2) do not apply and this limited rule set cannot determine whether an action is lawful: the result is 'unknown', and other provisions have not been evaluated.
- Prompt to the user: Describe what happened after the arrest: whether the person was told why, whether they asked for a lawyer, how long they have been held, and under what kind of law they were arrested, if you know.

### Facts and the question asked when one is missing

- `arrested` — Was the person arrested?
- `enemy_alien` — Is the person, for the time being, an enemy alien?
- `preventive_detention` — Was the person arrested or detained under a law providing for preventive detention?
- `custody_over_24h` — Has the person been held for more than 24 hours since the arrest, not counting the time needed for the journey to the magistrate's court?
- `magistrate_authorised` — Has a magistrate authorised the person's further custody?

### Rule `grounds-prohibited` — PROHIBITED (priority 100)

- Action assessed (hypothetical): Keeping the arrested person in custody without telling them the grounds of arrest
- When: arrested eq True AND enemy_alien eq False AND preventive_detention eq False
- Required facts: arrested, enemy_alien, preventive_detention
- Paraphrase: under Article 22(1), a person who is arrested may not be held in custody without being told, as soon as may be, the grounds for the arrest.
- Quote (verbatim): “No person who is arrested shall be detained in custody without being informed, as soon as may be, of the grounds for such arrest”
- Source: Art. 22(1), PDF p. 42 (derived reference p. 11)

### Rule `lawyer-prohibited` — PROHIBITED (priority 100)

- Action assessed (hypothetical): Refusing the arrested person the right to consult a legal practitioner of their choice
- When: arrested eq True AND enemy_alien eq False AND preventive_detention eq False
- Required facts: arrested, enemy_alien, preventive_detention
- Paraphrase: under Article 22(1), a person who is arrested may not be denied the right to consult, and to be defended by, a legal practitioner of their choice.
- Quote (verbatim): “nor shall he be denied the right to consult, and to be defended by, a legal practitioner of his choice”
- Source: Art. 22(1), PDF p. 42 (derived reference p. 11)

### Rule `custody-24h-prohibited` — PROHIBITED (priority 100)

- Action assessed (hypothetical): Keeping the arrested person in custody beyond 24 hours (journey time to the court excluded) without a magistrate's authority
- When: arrested eq True AND enemy_alien eq False AND preventive_detention eq False AND custody_over_24h eq True AND magistrate_authorised eq False
- Required facts: arrested, enemy_alien, preventive_detention, custody_over_24h, magistrate_authorised
- Paraphrase: under Article 22(2), a person who is arrested and detained in custody must be produced before the nearest magistrate within twenty-four hours of the arrest, not counting the time needed for the journey from the place of arrest to the magistrate's court, and may not be held beyond that period without a magistrate's authority.
- Quote (verbatim): “shall be produced before the nearest magistrate within a period of twenty-four hours of such arrest excluding the time necessary for the journey from the place of arrest to the court of the magistrate”
- Quote (verbatim): “no such person shall be detained in custody beyond the said period without the authority of a magistrate”
- Source: Art. 22(2), PDF p. 43 (derived reference p. 12)

### Cited text (as committed in the Part III extraction)

**Article 22(1)**

> 22. Protection against arrest and detention in certain cases.—(1) No person who is arrested shall be detained in custody without being informed, as soon as may be, of the grounds for such arrest nor shall he be denied the right to consult, and to be defended by, a legal practitioner of his choice.

**Article 22(2)**

> (2) Every person who is arrested and detained in custody shall be produced before the nearest magistrate within a period of twenty-four hours of such arrest excluding the time necessary for the journey from the place of arrest to the court of the magistrate and no such person shall be detained in custody beyond the said period without the authority of a magistrate.

Checks for an approval (all must be true): facts_neutral_and_complete, rules_match_cited_clauses, citations_and_pages_correct, nothing_reads_as_legal_advice.

