# Role Play with written decisions and role learning: one proposal

Status: **approved by the owner and implemented on 19 Oct 2026, as recorded in ADR 0018** (`docs/adr/0018-role-play-written-decisions.md`), which is authoritative where the two differ: per-clause results, situation facts, the `CONFLICT_ASSESSMENT_NOT_AVAILABLE` code and the retry semantics are defined there. No migration. No content is approved.

## 1. Where things stand

| Requirement | Implemented (code and tests) | Reviewed coverage | Remaining gap |
|---|---|---|---|
| Choose a role, including Prime Minister | Roles list and role screens (app); `GET /role-play/roles` serves verified roles only | none: the Prime Minister profile is an unreviewed draft | review; Part V load (§4) |
| "Understand your role": powers and responsibilities; limits and prohibited actions; decisions needing another authority; office vs institution | Profile tooling with all four sections, every item naming its holder, quotes checked verbatim (`scripts/role_profile/`). App shows the four sections when records carry the §3D fields, otherwise powers and limits | none | §3D; review |
| Realistic fictional situations with predefined options | Existing Role Play engine. Prime Minister draft: 3 situations, 8 options, outcomes cited to exact clauses (`role_play_pm_candidates.json`) | none | review |
| "Write your own decision", with targeted questions and no invented facts | `RolePlayAssessmentService`: Gemini extraction (provided facts need the learner's own words), retrieval, Rule Engine. App card, shown only when a session offers it | none | §3A–C; review of the rule set |
| Four assessment labels; why; provisions; missing procedures; compliant alternative; educational, not a verdict | Pure mapping with reviewed rule text kept apart from AI wording; conditions; "Compliant alternative" taken from reviewed rules; fixed notice | none | — |
| Learning feedback, history, resume, final summary, educational scoring | Feedback line per action. Existing session history and resume. Clarification and coverage gaps score 0 | — | §3C history for written steps; §3E summary |
| Prime Minister sources beyond Part III | Part V extraction of Articles 52–53 and 74–78 through the Part III pipeline, deterministic, footnotes matched | none | review; more provisions and rules (§4) |

Tests (19 Oct):

- backend: assessment end to end on the Prime Minister rules (6), profile and Part V checks (9), engine evidence (23);
- app: written decisions (5), role learning (5).

## 2. How it fits together (reusing what works)

- **Role learning** uses `role` records, served verified-only.
- **Situations** use the Role Play graph: nodes, options and reviewed outcomes with citations and score.
- **A written decision:**
  - The Role Play scenario's rule set is the Scenario Engine scenario linked by `content_relation` (`scenario` —`applies_to`→ `role_play_scenario`). Both types already exist, so no schema change.
  - `ScenarioService.analyze` runs Gemini extraction (only facts with evidence count), retrieval and the deterministic Rule Engine. The typed text is kept only in `scenario_session`, which export and deletion already cover.
  - `assess_result` maps each touched action to one of four verdicts, with conditions, a compliant alternative, citations and the feedback line. Untouched actions are dropped. A decision touching no reviewed fact is "outside coverage" and asks nothing.
- **Evidence rule:** assumed, unclear or unknown facts never establish or exclude a condition. An outranking rule that is still undecided blocks a final status only when it would give a different one.

## 3. Protected-contract changes (one set, all additive, no migration)

**A. `POST /role-play/sessions/{id}/custom-decisions`**

- Bearer auth. The caller's own active session. `Idempotency-Key` required; a repeat returns the original (200, `meta.replayed`).
- Request: `{ "text": string, 1–1,000 characters }`. Never logged.
- Response 201: `{ "data": { "assessment": Assessment, "session": SessionView, "xp_awarded": 0 }, "meta": { "replayed": false } }`.
- `Assessment` fields:
  - `verdict`: `allowed` | `not_allowed` | `conditions_required` | `cannot_determine`
  - `label`: server wording, one of the four required labels
  - `reason`: `missing_facts` | `outside_coverage` | null
  - `questions`, `score_delta`, `notice`
  - `actions[]`, each with:
    - `action`, `verdict`, `label`, `reason`;
    - `why` (the reviewed paraphrase) and `model_explanation` (Gemini wording, labelled as AI-assisted);
    - `conditions[]`, `compliant_alternative`, `questions[]`;
    - `citations[]` (Citation), `learned`.
- Errors:
  - 409 `ASSESSMENT_NOT_AVAILABLE` (new code) when no linked, verified rule set exists;
  - 503 when `scenario_ai_enabled` is off or the free-tier quota is exhausted (existing ceilings; no paid fallback);
  - 422 for invalid text; 404 for another user's session.
- Switch: `ROLE_PLAY_CUSTOM_DECISIONS`, off by default.
- A written decision never moves the node. It is recorded as a step (C).

**B. `SessionView.custom_decisions: bool`** (optional). True only when A is switched on and a linked, verified rule set exists. The app shows "Write your own decision" only then.

**C. Written steps in history.**

- Stored in existing `role_play_step` columns: `option_id = null`; `status` holds the verdict; `explanation_snapshot` = why; `consequence_snapshot` = learned; `citations_snapshot`; `score_delta`; `rubric_version = "written-1"`.
- `StepView` gains optional `kind` (`option` | `written`), `verdict` and `learned`. For written steps `status` stays `null`, so the meaning of `OutcomeStatus` is unchanged.

**D. Role profile fields.** `PowerItem` (JSONB in `role.powers` / `role.limitations`, and in `GET /role-play/roles`) gains three optional fields; existing rows still validate:

- `kind`: `power` | `responsibility` | `limit` | `prohibited` | `requires_approval` | `who_holds`
- `holder`: `individual_office` | `council_of_ministers` | `president` | `parliament` | `constitution`
- `requires`: the authority, approval or procedure needed

The Role Play role loader writes them from the reviewed profile.

**E. Final summary.** When a session is completed, `SessionView` gains an optional `summary`: counts per outcome status and verdict, plus the `learned` lines in order. It is computed from steps and not stored.

**Scoring** (educational, within rubric bounds −10…10):

| Verdict | Points |
|---|---|
| allowed | +2 |
| conditions required | +1 |
| not allowed | −1 |
| cannot determine (missing facts or outside coverage) | **0** |

Predefined options keep their reviewed points.

## 4. Sources

**Extracted (unreviewed)**

- File: `backend/data/processed/part_v_executive_articles.jsonl`, manifest key `part_v_executive_articles`.
- Contents: Articles 52, 53, 74, 75, 76, 77, 78.
- Re-running is byte-identical. Part III files are unchanged; their `--verify` passes.
- Anomalies listed for the reviewer: a mid-sentence paragraph break in 74(2), and two "no space before digit" footnote cases.
- **Printed pages** are derived as PDF page − 31 (the offset ADR 0012 set for Part III) and must be confirmed against the printed pages.
- **Not extracted:** Articles 54–73. Articles 60 and 69 print the oath's alternatives stacked; the pipeline refuses rather than guess, and a faithful layout rule is needed.

**Needed for the complete Prime Minister experience (identified, not yet sourced or extracted)**

- Constitution Articles:
  - 85 (sessions, prorogation, dissolution);
  - 86–88 (addresses; Ministers' rights in the Houses);
  - 111 (assent);
  - 112–117 (financial procedure);
  - 123 (ordinances);
  - 352, especially (3) (the Union Cabinet's written decision before a Proclamation);
  - 356, 360;
  - 72 (pardons, on advice).
- Schedules: Second (salaries), Third (oaths), Tenth, paragraph 2 (cited by 75(1B)).
- Procedural rules (not in the approved PDF; each needs an approved official source document):
  - the Government of India (Transaction of Business) Rules and (Allocation of Business) Rules, made under Article 77(3);
  - the Lok Sabha Rules of Procedure for confidence and no-confidence motions.
- Model memory is never used as authority. Each of these needs an official source, extraction and review before any rule cites it.

**Loading Part V (no migration).**

- `article.part` already exists. Loading needs a Part V loader that mirrors the Part III loader, followed by review of the Part V Articles.
- Retrieval needs those Articles chunked and embedded: a handful of chunks within the free embedding tier.
- Until then the Prime Minister content cannot be served, because Role Play citations must point at verified Articles.

## 5. Drafts awaiting review (nothing approved)

| Draft | File | Fingerprint |
|---|---|---|
| Prime Minister profile (18 items) | `role_profile_candidates.json` | `7ac3b612…` |
| Prime Minister Role Play scenario | `role_play_pm_candidates.json` | `9212c3eb…` |
| Prime Minister written-decision rule set (8 rules) | `scenario_pm_candidates.json` | `aae4f982…` |
| Part V extraction (7 Articles) | `part_v_executive_articles.jsonl` | review via a packet |

## 6. Delivery plan (23 October review)

| Day | Work | Needs |
|---|---|---|
| 19 Oct (done) | Everything in §1 "Implemented" | — |
| 20 Oct | Implement §3A–E behind the switch; Part V loader and content links; tests on the guarded test database | approval of §3 |
| 20–21 Oct | Review of the Part V extraction and the Prime Minister drafts | your review |
| 21 Oct | Load approved content into demo (no migration); index Part V; phone test of written decisions | the above |
| 22 Oct | Integration, phone verification, release packaging, rehearsal | — |
| 23 Oct | Review: Prime Minister (profile, 3 situations, written decisions on Articles 74/75/78), the two existing roles, learning screens | — |

**What the deadline affects (not silently dropped):**

- The Prime Minister's emergency, ordinance, financial and dissolution situations, and anything resting on the business rules, need the sources in §4.
- Realistic estimate: 3–5 working days after you approve those source documents (extraction including the oath-layout rule, drafting, your review).
- Until then the app says those matters are outside reviewed coverage.
