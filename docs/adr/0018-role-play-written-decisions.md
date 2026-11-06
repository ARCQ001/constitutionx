# ADR 0018: Role Play written decisions, role profiles, assessment history and summary

- **Status:** accepted. The owner approved the bounded additive design on 19 Oct 2026. It is off by default and needs no migration.
- **Scope:** §9.7 Role Play, §19 Role Play, §17/§18 Scenario Engine, §9.5 idempotency, §9.6 rate limits.
- **Not in scope:** anything that needs a migration, a new PostgreSQL enum value, or a change to an existing response field's meaning. Those are proposed separately.

## Context

The owner requires that a learner can write their own decision in a Role Play situation and have it assessed:

- Gemini extracts facts and helps explain;
- retrieval supplies reviewed sources;
- deterministic rules decide.

The result is shown under four labels, with reasons, citations, missing procedures and a compliant alternative. Clarification and coverage gaps are never scored, and the assessment never advances the scenario.

## Decision

### Endpoint

`POST /api/v1/role-play/sessions/{id}/custom-decisions`

**Order of checks** (as in §7.2):

1. Bearer authentication → 401.
2. Body validation → 400.
3. Rate limit → 429. The call counts against **Scenario Engine, 15 per hour per user**, because it costs a model call. It does not use the role-play decisions bucket.
4. The service.

**Header.** `Idempotency-Key` is required (§9.5).

**Request.** `{"text": string}`. The text is trimmed and must be 1–1,000 characters; otherwise 400. It is never logged.

**Response 201** (first submission), or **200** with `meta.replayed: true` for a repeat:

```json
{"data": {
   "assessment": {
     "verdict": "allowed | not_allowed | conditions_required | cannot_determine",
     "label": "…server wording of the four required labels…",
     "reason": "missing_facts | outside_coverage | null",
     "summary": "…one plain sentence…",
     "clauses": [{
       "clause": "Article 75(1A)", "action": "…", "result": "allowed | not_allowed | conditions_required | unresolved",
       "why": "…reviewed paraphrase…", "conditions": ["…"], "compliant_alternative": "…|null",
       "questions": ["…"], "citations": [Citation]
     }],
     "outside_coverage": ["…areas the decision touches that no reviewed rule covers…"],
     "situation_facts": [{"key": "…", "value": …, "statement": "…"}],
     "conflicts": ["…your text said X; this situation sets Y; the situation's fact was used…"],
     "assumptions_not_used": ["…"],
     "questions": ["…"],
     "model_explanation": "…|null",
     "learned": ["…what the decision shows about the role's powers and limits…"],
     "score_delta": 0,
     "next_action": "answer_questions | choose_an_option | revise_or_choose",
     "next_action_text": "…",
     "notice": "Educational consequence under the evaluated rules only …"
   },
   "step": StepView,
   "session": SessionView,
   "xp_awarded": 0},
 "meta": {"replayed": false}}
```

### Errors

| Status | When |
|---|---|
| 401 | missing or invalid bearer token |
| 400 | body invalid; `Idempotency-Key` missing or malformed |
| 404 `RESOURCE_NOT_FOUND` | the session is absent **or belongs to another account** (never 403, so its existence is not disclosed) |
| 409 `CONFLICT_INVALID_TRANSITION` | the session is not active (completed or abandoned) |
| 409 `CONFLICT_IDEMPOTENCY_KEY_REUSED` | the key was used with another payload, including a predefined-option decision |
| 409 `CONFLICT_ASSESSMENT_NOT_AVAILABLE` | the switch is off, or the scenario has no linked, verified rule set |
| 429 | rate limit |
| 503 `UPSTREAM_UNAVAILABLE` / 504 `AI_UPSTREAM_TIMEOUT` | the model is unavailable, the free-tier quota is exhausted (no paid fallback), or the deadline passed; **nothing is written** |
| 200 with `assessment = null` and `emergency` set | an emergency described in the text; the help message leads and nothing is assessed or recorded |

`CONFLICT_ASSESSMENT_NOT_AVAILABLE` is the only new code. It is an application error code, not a database enum.

### Ownership

The session must belong to the caller and be active. The Role Play scenario must still be served. The rule set is the verified Scenario Engine scenario linked by `content_relation` (`scenario` —`applies_to`→ `role_play_scenario`), with at least one verified rule in effect.

### Assessment, and how it stays apart from progress

**Facts.**

- Situation facts are server-held, reviewed facts of the **current node**, kept in `decision_node.state.variables`; the fictional House of 540, for example.
- They are not extracted from the learner's text and are never overwritten by it.
- A contradicting statement is reported in `conflicts`, and the situation's fact is used.
- The learner's facts count only as `provided` with their own words as evidence. Assumed facts are listed in `assumptions_not_used`.
- Counts compared numerically must be positive integers, otherwise unclear. Minister counts include the Prime Minister.

**Per clause.** Every rule of every action the decision touches is evaluated by the Rule Engine (`check_rules`):

- a rule that holds is reported with its own status, explanation, conditions and citation. Same-status rules are **all** kept;
- a rule that is undecided is reported as `unresolved`, with its questions;
- a rule that fails on provided facts does not apply and is not listed.

**Overall verdict**, in order:

1. any applicable prohibition that holds → `not_allowed` (a supported prohibition is never hidden by a procedural pass);
2. otherwise any unresolved applicable rule → `cannot_determine` (`missing_facts`), so there is no unconditional pass while a check is open;
3. otherwise any condition → `conditions_required`, with the conditions of every holding rule;
4. otherwise `allowed`, worded "no prohibition was found in the evaluated clauses", never a legal clearance;
5. nothing applicable → `cannot_determine` (`outside_coverage`).

**Scoring.**

| Verdict | Points |
|---|---|
| allowed | +2 |
| conditions required | +1 |
| not allowed | −1 |
| cannot determine | 0 |

Bounds −10…10 (rubric unchanged). **No XP** is awarded for written decisions (`xp_awarded: 0`).

**Never advances.** `current_node_id` and session status never change. The learner continues by choosing a predefined option; `next_action` says so explicitly:

- `answer_questions`: the learner may write again with the missing facts;
- `choose_an_option`: the assessment is recorded and the scenario continues with an option;
- `revise_or_choose`: outside coverage.

### History, resume and summary (stored in existing columns)

**A written step** is a `role_play_step` row:

| Column | Value |
|---|---|
| `option_id` | `null` |
| `node_id` | the current node |
| `status` | the verdict |
| `score_delta` | as above |
| `explanation_snapshot` | the assessment JSON, validated on read by `WrittenAssessment` |
| `consequence_snapshot` | the learned lines |
| `citations_snapshot` | the cited clauses |
| `rubric_version` | `"written-1"` |

A step with `rubric_version` `written-1` is read as a written step.

**`StepView`** gains optional `kind` (`option` | `written`), `verdict`, `assessment` and `learned`. For written steps `status` is `null`, so `OutcomeStatus` keeps its meaning.

**Resume.** `GET /role-play/sessions/{id}` returns written steps with their assessments in order.

**`SessionView`** gains:

- `custom_decisions: bool`: true only when the switch is on and a linked, verified rule set exists;
- `summary`, when completed: steps by outcome and verdict, total educational points, and the learned lines in order. It is computed, not stored.

### Retry semantics

- **Fingerprint:** `{"kind": "written", "session_id", "text_sha256"}` (whitespace-trimmed text).
- **Scope:** the durable record uses the existing `request_idempotency` endpoint `role_play.decisions`, so no enum value is added. The record holds `role_play_step_id` = the written step and `xp_awarded` = 0.
- **Repeats:**
  - the same key and payload return the recorded assessment exactly (200, replayed), with no new step, history row, score change, XP or `scenario_session`;
  - the same key with another payload, including an option decision, returns 409.
- **Order of work:**
  1. The model call runs **before** the user's lock.
  2. Under the lock the key is checked again. If a twin committed meanwhile, its result is returned and this run is discarded unwritten.
  3. The analysis (`scenario_session`), the step, the score and the idempotency row are written in **one** transaction.
- A model failure writes nothing. A retry with the same key then runs again: the model attempt counts against the daily quota, but no history is duplicated.

### Retention, export and deletion

- **The typed text** is kept only in `scenario_session.input_text` (REQ-ACC-011: never logged or sent to analytics). It is included in `GET /auth/me/export` (`scenario_sessions`) and deleted with the account (`ON DELETE CASCADE`).
- **Written steps** contain no raw text: only the assessment, which holds the learner's quoted evidence spans. They are exported with the session's steps and deleted with the account.
- **The idempotency record** is deleted with the account (existing policy).

### Role profile fields

`PowerItem` (JSONB in `role.powers` / `role.limitations`, served by `GET /role-play/roles`) gains three optional fields. Existing rows still validate. The role loader writes them from the reviewed profile.

- `kind`: `power` | `responsibility` | `limit` | `prohibited` | `requires_approval` | `who_holds`
- `holder`: `individual_office` | `council_of_ministers` | `president` | `parliament` | `constitution`
- `requires`: text

### Page numbers

The approved PDF prints no page numbers. Wherever the record field `printed_page` (or `Citation.page`) holds `PDF page − 31`, displays must label it a **derived reference page**, or show the PDF page. Review tooling shows the PDF page first.

### Switch

`ROLE_PLAY_CUSTOM_DECISIONS` (setting `role_play_custom_decisions_enabled`) defaults to off. With it off, the endpoint returns 409 `CONFLICT_ASSESSMENT_NOT_AVAILABLE` and `custom_decisions` is false.

## Consequences

- The existing decision path, the four Scenario statuses and every stored row keep their meaning.
- A learner's history now mixes option steps and written steps. Clients that ignore `kind` still see valid steps.
- Anything broader, such as XP for written decisions, advancing the scenario from a written decision, or a new idempotency enum value, needs a separate decision.
