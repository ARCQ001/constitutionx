# Role Play review sheet

Generated from `docs/content-review/role_play_candidates.json`. Review each scenario
with the cited pages of the approved PDF open (SHA-256 `4c8e93689ec245e2…`). Record a decision only in
`backend/data/processed/reviews/role_play.jsonl`; nothing here is a decision.

## An arrest at the station (`rp-arrest-article-22`, version 1)

- review_sha256: `81effc12ba3fbfd313d61394c26e304a0975a50f31e4580f5e9ecdf46d159178`
- origin: ai_generated (drafted by the coding agent; the agent cannot approve it)
- Role: **Officer in charge of a police station (illustrative)** — An imagined officer in charge of a police station, used to show the protections Article 22 gives a person who is arrested.
- Basis: Article 22(1) and (2) set out what must happen once a person is arrested and detained in custody; Article 22(3) states when those two clauses do not apply.
- Scenario: A person is arrested on suspicion of theft. Decide what happens in the first day of custody.

### Situation `grounds`

You are the officer in charge. R has just been arrested at 10:00 on suspicion of theft under the ordinary criminal law and brought to the station. R is not an enemy alien, and R has not been arrested or detained under any law providing for preventive detention. R asks why they have been arrested.

- **Tell R the grounds of the arrest now** — Explain to R why they have been arrested.
  - PERMITTED, score +4, next → `lawyer`
  - Explanation: Article 22(1): no person who is arrested shall be detained in custody without being informed, as soon as may be, of the grounds for such arrest.
  - Consequence: R knows why they are being held and can respond to it.
  - Sources: Art. 22(1), PDF p. 42 (derived reference p. 11)
- **Keep R in custody without saying why** — Hold R and give no reason for the arrest.
  - PROHIBITED, score -4, next → `lawyer`
  - Explanation: Article 22(1) forbids detaining an arrested person in custody without informing them, as soon as may be, of the grounds for the arrest.
  - Consequence: Holding R without telling them the grounds would go against Article 22(1).
  - Sources: Art. 22(1), PDF p. 42 (derived reference p. 11)

### Situation `lawyer`

R now asks to speak to a lawyer of their own choice before anything else happens.

- **Let R consult the lawyer of their choice** — Arrange for R to speak to their chosen lawyer.
  - PERMITTED, score +3, next → `deadline`
  - Explanation: Article 22(1): an arrested person shall not be denied the right to consult, and to be defended by, a legal practitioner of their choice.
  - Consequence: R can take advice from the lawyer they chose.
  - Sources: Art. 22(1), PDF p. 42 (derived reference p. 11)
- **Refuse until questioning is over** — Tell R they may not speak to a lawyer yet.
  - PROHIBITED, score -4, next → `deadline`
  - Explanation: Article 22(1) says an arrested person shall not be denied the right to consult, and to be defended by, a legal practitioner of their choice.
  - Consequence: Refusing R a lawyer of their choice would go against Article 22(1).
  - Sources: Art. 22(1), PDF p. 42 (derived reference p. 11)

### Situation `deadline`

It is 09:00 the next morning, 23 hours after the arrest. The nearest magistrate's court is a short drive away. No magistrate has authorised any further custody.

- **Produce R before the nearest magistrate now** — Take R to the nearest magistrate's court within 24 hours of the arrest (journey time to the court excluded).
  - PERMITTED, score +4, next → `end`
  - Explanation: Article 22(2): every person arrested and detained in custody shall be produced before the nearest magistrate within twenty-four hours of the arrest, excluding the time needed for the journey to the court.
  - Consequence: Whether R stays in custody is now for the magistrate.
  - Sources: Art. 22(2), PDF p. 43 (derived reference p. 12)
- **Keep R another day without a magistrate** — Hold R beyond 24 hours (journey time to the court excluded) with no magistrate's authority.
  - PROHIBITED, score -5, next → `end`
  - Explanation: Article 22(2) says no person arrested shall be detained in custody beyond twenty-four hours (excluding the journey to the court) without the authority of a magistrate.
  - Consequence: Holding R beyond that period without a magistrate's authority would go against Article 22(2).
  - Sources: Art. 22(2), PDF p. 43 (derived reference p. 12)
- **First check whether an exception applies** — Look at Article 22(3) before deciding.
  - CONDITIONAL, score +1, next → `exception`
  - Explanation: Article 22(3) lists the only cases where clauses (1) and (2) do not apply: an enemy alien, or a person arrested or detained under a preventive-detention law. Whether the 24-hour rule applies depends on those facts.
  - Consequence: You check the facts of R's arrest against Article 22(3).
  - Sources: Art. 22(3), PDF p. 43 (derived reference p. 12)

### Situation `exception`

Article 22(3) says clauses (1) and (2) do not apply to a person who is for the time being an enemy alien, or to a person arrested or detained under a law providing for preventive detention. The facts given at the start settle both: R is not an enemy alien, and R was not arrested or detained under a preventive-detention law. Neither exception applies.

- **Produce R before the nearest magistrate now** — Take R to the nearest magistrate's court within 24 hours of the arrest (journey time to the court excluded).
  - PERMITTED, score +3, next → `end`
  - Explanation: No Article 22(3) exception applies to R, so Article 22(2) applies: R must be produced before the nearest magistrate within twenty-four hours of the arrest, excluding the time necessary for the journey from the place of arrest to the magistrate's court.
  - Consequence: Whether R stays in custody is now for the magistrate.
  - Sources: Art. 22(2), PDF p. 43 (derived reference p. 12); Art. 22(3), PDF p. 43 (derived reference p. 12)
- **Keep R another day without a magistrate** — Hold R beyond 24 hours (journey time to the court excluded) with no magistrate's authority.
  - PROHIBITED, score -5, next → `end`
  - Explanation: No Article 22(3) exception applies to R, so Article 22(2) forbids detaining R beyond twenty-four hours, excluding the time necessary for the journey from the place of arrest to the magistrate's court, without the authority of a magistrate.
  - Consequence: Holding R beyond that period would go against Article 22(2).
  - Sources: Art. 22(2), PDF p. 43 (derived reference p. 12); Art. 22(3), PDF p. 43 (derived reference p. 12)

### Situation `end` (end)

The scenario ends here. Look back over your decisions and their sources.


### Cited text (as committed in the Part III extraction)

**Article 22(1)**

> 22. Protection against arrest and detention in certain cases.—(1) No person who is arrested shall be detained in custody without being informed, as soon as may be, of the grounds for such arrest nor shall he be denied the right to consult, and to be defended by, a legal practitioner of his choice.

**Article 22(2)**

> (2) Every person who is arrested and detained in custody shall be produced before the nearest magistrate within a period of twenty-four hours of such arrest excluding the time necessary for the journey from the place of arrest to the court of the magistrate and no such person shall be detained in custody beyond the said period without the authority of a magistrate.

**Article 22(3)**

> (3) Nothing in clauses (1) and (2) shall apply—
> (a) to any person who for the time being is an enemy alien; or
> (b) to any person who is arrested or detained under any law providing for preventive detention.

Checks for an approval (all must be true): situations_fair_and_neutral, outcomes_match_cited_clauses, citations_and_pages_correct, nothing_reads_as_legal_advice.

## Water from the village well (`rp-public-well-articles-15-17`, version 1)

- review_sha256: `e79270d57c34161d1e9096797e2c4c9282bff74111d2a121baeb0ae3333eaac3`
- origin: ai_generated (drafted by the coding agent; the agent cannot approve it)
- Role: **Head of a village council (illustrative)** — An imagined head of a village council responsible for a public well, used to show how Articles 15(2) and 17 apply.
- Basis: Article 15(2)(b) bars any disability or restriction on the use of wells maintained out of State funds or dedicated to public use on grounds only of religion, race, caste, sex or place of birth; Article 17 abolishes untouchability and forbids its practice in any form.
- Scenario: Some residents want to keep one community away from a well paid for out of public funds. Decide how the council responds.

### Situation `demand`

You head the village council. The village well was built and is maintained out of public funds. Some residents demand that families of one caste, who are Indian citizens like the other families in the village, be stopped from drawing water from it.

- **Keep the well open to every resident** — Refuse the demand and keep the well open to all.
  - PERMITTED, score +4, next → `notice`
  - Explanation: Article 15(2)(b): no citizen shall, on grounds only of religion, race, caste, sex or place of birth, be subject to any restriction with regard to the use of wells maintained wholly or partly out of State funds or dedicated to the use of the general public.
  - Consequence: Every family can keep drawing water from the well.
  - Sources: Art. 15(2), PDF p. 37 (derived reference p. 6); Art. 15(2)(b), PDF p. 38 (derived reference p. 7)
- **Stop those families from using the well** — Agree to the demand and bar the families of that caste.
  - PROHIBITED, score -5, next → `notice`
  - Explanation: Article 15(2)(b) forbids subjecting any citizen, on grounds only of caste, to a restriction on the use of a well maintained out of State funds or dedicated to public use.
  - Consequence: Barring those families would go against Article 15(2)(b).
  - Sources: Art. 15(2), PDF p. 37 (derived reference p. 6); Art. 15(2)(b), PDF p. 38 (derived reference p. 7)

### Situation `notice`

A few days later, a group puts up a notice at the well saying members of that community must not touch the bucket, and calls them "untouchable".

- **Remove the notice and report it** — Take the notice down and report what happened to the authorities.
  - PERMITTED, score +4, next → `end`
  - Explanation: Article 17: untouchability is abolished and its practice in any form is forbidden; the enforcement of any disability arising out of untouchability is an offence punishable in accordance with law.
  - Consequence: The notice no longer bars anyone, and the matter can be dealt with in accordance with law.
  - Sources: Art. 17, PDF p. 40 (derived reference p. 9)
- **Have the well-keeper enforce the notice** — Tell the well-keeper to turn those families away as the notice says.
  - PROHIBITED, score -5, next → `end`
  - Explanation: Article 17 forbids the practice of untouchability in any form and makes the enforcement of any disability arising out of untouchability an offence punishable in accordance with law; Article 15(2)(b) also bars a caste-based restriction on the use of a public well.
  - Consequence: Enforcing the notice would be enforcing a disability arising out of untouchability, which Article 17 makes an offence.
  - Sources: Art. 17, PDF p. 40 (derived reference p. 9); Art. 15(2), PDF p. 37 (derived reference p. 6); Art. 15(2)(b), PDF p. 38 (derived reference p. 7)

### Situation `end` (end)

The scenario ends here. Look back over your decisions and their sources.


### Cited text (as committed in the Part III extraction)

**Article 15(2)**

> (2) No citizen shall, on grounds only of religion, race, caste, sex, place of birth or any of them, be subject to any disability, liability, restriction or condition with regard to—
> (a) access to shops, public restaurants, hotels and places of public entertainment; or
> (b) the use of wells, tanks, bathing ghats, roads and places of public resort maintained wholly or partly out of State funds or dedicated to the use of the general public.

**Article 15(2)(b)**

> (2) No citizen shall, on grounds only of religion, race, caste, sex, place of birth or any of them, be subject to any disability, liability, restriction or condition with regard to—
> (b) the use of wells, tanks, bathing ghats, roads and places of public resort maintained wholly or partly out of State funds or dedicated to the use of the general public.

**Article 17**

> 17. Abolition of Untouchability.—“Untouchability” is abolished and its practice in any form is forbidden. The enforcement of any disability arising out of “Untouchability” shall be an offence punishable in accordance with law.

Checks for an approval (all must be true): situations_fair_and_neutral, outcomes_match_cited_clauses, citations_and_pages_correct, nothing_reads_as_legal_advice.

