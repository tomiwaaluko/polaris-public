# Failure report reference

[schema.json](schema.json) is authoritative. Unknown keys are rejected and every key is
required.

## Taxonomy

`failure_classes` counts cases without a usable answer. Keys are a class, optionally
with a code from the runner, such as `model:truncated`.

| Class | Meaning | Counts against the model? |
|---|---|---|
| `model` | A response came back and was unusable: `refusal`, `truncated`, `invalid_json`, `schema_violation`. | Yes |
| `infra` | No usable outcome: `timeout`, `rate_limited`, `api_error`. | No, report separately |
| `harness` | The request was refused before it was sent, or was malformed. | No, this is a bug on our side |

The other per-arm fields:

| Field | What to put there |
|---|---|
| `cases` | All cases assigned to the arm. The denominator for the counts. |
| `stop_reasons` | Count per stop reason, such as `end_turn` or `max_tokens`. Empty for model-free arms. |
| `schema_errors` | Responses that did not parse or did not match the schema. |
| `evidence_failures` | Count per evidence problem, such as a quotation that is not in the source. A case can have several. |
| `cost_usd` | Decimal string in plain notation, at most 12 decimals. `"0"` for model-free arms. |
| `latency_p50_s`, `latency_p95_s` | Seconds, or `null` when not measured. |

A complete answer with a wrong decision is not a failure class. Describe it in a
hypothesis, or in an example's `failure` on dev.

## Issue codes

| Code | Meaning |
|---|---|
| `confirm-has-examples` | Examples are present although the split is `confirm`. |
| `confirm-has-hypotheses` | Confirm reports cannot suggest experiments. |
| `heldout-used` | `heldout_used` is not `false`. |
| `evidence-missing`, `experiment-missing` | A hypothesis lacks evidence or a concrete experiment. |
| `experiment-not-dev-only` | A proposed experiment uses held-out, sealed or confirm data. |
| `failure-class-unknown` | A key in `failure_classes` is not `model`, `infra` or `harness`. |
| `example-unknown-arm` | An example names an arm that is not in the report. |
| `count-exceeds-cases`, `latency-order` | A count is larger than `cases`, or p50 is above p95. |
| `schema-KEYWORD` | The named JSON Schema keyword failed. |

`experiment-not-dev-only` is a phrase check. Saying that held-out data stays untouched is
fine. It can miss a paraphrase, so read your own proposals before handing over.
