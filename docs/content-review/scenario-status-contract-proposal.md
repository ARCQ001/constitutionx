# Scenario results: why an action is undetermined (applied)

Status: **approved by the owner and applied, 19 Oct 2026.** It is an additive change. The four status meanings are unchanged, and there is **no migration** (the `scenario_rule_status` database enum is untouched).

## Evidence rule (Rule Engine)

Only a `provided` fact counts as evidence. A predicate on an `inferred` (assumed), `ambiguous`, `unknown` or absent fact is **unset**: it neither establishes nor excludes a condition, and it becomes a fact dependency and a question. An assumed fact is asked to be confirmed.

- **AND** (`all`): established only if every predicate holds. One provided failure rules the rule out.
- **OR** (`any`): one *provided* true branch establishes it even if other branches are unset. It fails only when every branch fails on provided facts.
- **Outranking:** a rule that would outrank the winner (by priority, then severity) but is still unset keeps the winner from being final. The action is `conditional`, and `rule_status` holds the winner's own status.
- **Contradictions:** if the extractor reports one key twice with different values, the fact is `ambiguous`. It never decides anything.

This narrows spec §18.3 (`purpose.md`), which said an `inferred` fact "forces `conditional`". An inferred fact now gives an undetermined action with a confirming question. It still appears in `fact_dependencies`.

`conditional` remains legitimate in two cases:

1. a rule whose own status is `conditional` (conditions or approvals needed) is established by provided facts;
2. an established rule is not yet final because an outranking rule or a required fact is unconfirmed.

## Result fields (`ScenarioOption`, JSONB and the API response)

All three are optional. Absent means the older shape, so results stored earlier still validate.

| Field | Type | Meaning |
|---|---|---|
| `rule_status` | `"permitted" \| "prohibited" \| "conditional" \| null` | The deciding rule's own status. It equals `status` when that status is final. With `status = "conditional"` it says what the action would be once the listed facts are confirmed. |
| `undetermined_reason` | `"missing_facts" \| "outside_rule_set" \| null` | Set only when `status = "unknown"`. `missing_facts`: some rule is still unset, and `questions` would decide it. `outside_rule_set`: provided facts rule every rule out, so the reviewed rules do not cover the case and other provisions have not been evaluated. |
| `questions` | `string[]` (default `[]`) | The clarifying questions for this action alone. The result-wide `clarifying_questions` is unchanged. |

**App labels.** When a field is absent, the app falls back to the status label.

| Status | Extension field | Label shown |
|---|---|---|
| `conditional` | `rule_status: prohibited` | "May be prohibited, once the listed facts are confirmed" |
| `conditional` | `rule_status: permitted` | "May be permitted, …" |
| `conditional` | `rule_status: conditional` | "Conditions or approvals needed" |
| `unknown` | `missing_facts` | "Not decided yet: more information needed", plus the action's own questions |
| `unknown` | `outside_rule_set` | "Not determined: outside the rules checked", plus a coverage note that other provisions have not been evaluated |

## Content check (Scenario candidate tooling)

The earlier blanket ban on `conditional` rules is replaced:

- a `conditional` rule **must** list `conditions_needed` (the conditions or approvals, as plain statements);
- no other rule may list them;
- the loader appends them to the stored explanation ("Conditions or approvals needed: …").

The field is optional and left out of the fingerprint when empty, so existing fingerprints are unchanged.

## Tests

- `tests/unit/test_scenario_evidence.py`:
  - the former expected failure is now a passing regression test;
  - OR with an unknown, ambiguous or failing branch;
  - contradictory reports;
  - an outranking unset rule;
  - `outside_rule_set`.
- `tests/unit/test_scenario_result_extension.py`: legacy results validate; the new fields round-trip; invalid values are refused; the pipeline fills the fields per action.
- `tests/unit/test_scenario_candidates.py`: conditions are required for `conditional` rules and refused otherwise; the fingerprint is unchanged.
- `mobile/test/widget/scenario_screens_test.dart`: each label; legacy fallback; a malformed value is refused.
