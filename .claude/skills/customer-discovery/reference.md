# Discovery brief reference

[schema.json](schema.json) is authoritative. Unknown keys are rejected and every key is
required; use `null` where the table allows it.

| Field | Rule |
|---|---|
| `engagement_id` | lowercase letters, digits, `.`, `_`, `-`; at most 64 characters. Reused in the plan. |
| `customer.name` | An invented name. Put "(simulated)" in it. |
| `workload.workload_id` | A registered workload such as `payables`, or `null` if none fits. |
| `workload.volume_per_month` | Whole number or `null`. |
| `incumbent.error_rate` | Fraction from 0 to 1 (8% is `0.08`), or `null`. |
| `incumbent.cost_per_case_usd` | Number or `null`. |
| `constraints.max_budget_usd` | Decimal string such as `"0.50"`; `"0"` means no live spend. |
| `constraints.latency_p95_s`, `deployment` | `null` when not stated. |
| `success_criteria` | At least one, each with `metric`, `target`, `rationale`. |
| `unknowns` | Each with `question`, `assumption`, `impact`. |

## Issue codes

| Code | Meaning |
|---|---|
| `not-simulated` | `simulated`, `customer.synthetic` or `data_class` does not mark the brief as synthetic. |
| `claims-human-validation` | Text reads as a claim that a person approved, confirmed or validated something. |
| `metric-missing` | A success criterion has a blank or placeholder metric. |
| `blank-text` | A required text field is empty. |
| `schema-KEYWORD` | The named JSON Schema keyword failed, for example `schema-additionalProperties`. |

## How the claim check works

It matches phrases such as "customer approved", "human-validated", "validated by" and
"received sign-off" in every text field. "Approved by", "reviewed by" and similar are
allowed only in `workload.current_process` and `incumbent.description`, where they
describe the customer's own process, and never as "approved by the customer".

It does not understand negation: "not validated by a person" is also rejected. Write
"Human validation: none" instead. It also cannot catch every paraphrase, so rule 2 in
SKILL.md applies even when the check passes.
