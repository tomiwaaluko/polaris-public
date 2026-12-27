# Evaluation design reference

[schema.json](schema.json) is authoritative. Unknown keys are rejected and every key is
required.

## The plan object

`plan` is exactly what `EvalPlan.to_dict()` in `evalkit/plan.py` returns, with its
`null` fields written out.

| Field | Rule |
|---|---|
| `split` | `dev` or `confirm`. |
| `arms` | 1 to 6, unique names. Kinds: `baseline` (no model), `mock` (needs `fault_profile`), `claude` and `local` (need `model`). |
| `decision_rule` | `candidate_arm` and `reference_arm` name two different arms. Rates are from 0 to 1. |
| `budget_usd` | Decimal string, at most six decimals. |
| `metrics` | Ids. Each needs a definition in the top-level `metrics` list. |

`baselines` lists arm names or short descriptions. An arm that uses a model or a mock
cannot be listed there.

## Zero-event bound for the unsafe rate

With 0 unsafe decisions in `n` cases, the exact one-sided 95% upper bound is
`1 - 0.05 ** (1 / n)`. This is the best possible outcome, so a cap below it cannot pass.

| Cases | Bound at 0 events | | Cap | Cases needed at 0 events |
|---|---|---|---|---|
| 24 | 0.1173 | | 0.05 | 59 |
| 48 | 0.0605 | | 0.03 | 99 |
| 100 | 0.0295 | | 0.02 | 149 |
| 200 | 0.0149 | | 0.01 | 299 |

The bound assumes independent cases. With several cases per family the real uncertainty
is larger, so treat these case counts as minimums. The validator checks only this
minimum. It cannot tell whether the lift is well powered; that judgment is yours, and
its inputs belong in `sizing.reasoning`.

## Issue codes

| Code | Meaning |
|---|---|
| `rule-unknown-arm`, `rule-same-arm` | The decision rule does not compare two arms in the plan. |
| `duplicate-arm`, `duplicate-metric` | A name or id is used twice. |
| `no-model-free-baseline`, `baseline-uses-model` | A baseline arm is missing, or a model or mock arm is called one. |
| `metric-undefined`, `denominator-missing`, `unsafe-metric-missing` | A metric the plan needs is undefined, has no denominator, or is absent. |
| `splits-not-separated`, `confirm-used-for-tuning` | Dev and confirm are the same data, or the text plans tuning on confirm. |
| `families-exceed-cases`, `underpowered-not-declared` | Sizing is impossible, or cannot meet the unsafe cap and does not say so. |
| `plan-hash-mismatch` | The preview does not match the plan. The message prints the right hash. |
| `schema-KEYWORD` | The named JSON Schema keyword failed. |

`confirm-used-for-tuning` is a phrase check. It can miss a paraphrase, and a pass does
not prove that the split stayed sealed.
