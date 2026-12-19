# WardGate Adapter Specification (Polaris v1)

## Wire Input Contract

Every runner arm (Claude sync/batch, local Ollama 8B, deterministic regex baseline) receives exactly:

```json
{
  "case_id": "wg-dev-0001",
  "pathway": "LUMBAR_MRI",
  "note": "<synthetic clinical note text>"
}
```

- Allowed keys: strictly `{"case_id", "pathway", "note"}`. Extra keys (labels, cluster IDs, facts, or metadata) are rejected by `validate_wire_input`.
- Pathways: `LUMBAR_MRI`, `KNEE_ARTHROPLASTY`, `CT_ANGIOGRAPHY`.

## Common Response Envelope

Every runner arm emits:

```json
{
  "case_id": "wg-dev-0001",
  "response": { "...strict JSON schema payload..." },
  "failure": null,
  "latency_s": 0.42,
  "usage": {
    "input_tokens": 310,
    "output_tokens": 115,
    "cache_creation_input_tokens": 0,
    "cache_read_input_tokens": 0
  }
}
```

- `response`: parsed `dict` matching `get_response_schema()`, or `null` on failure.
- `failure`: `null` on success, or a typed string tag (`max_tokens`, `refusal`, `model_context_window_exceeded`, `timeout`, `schema_error`, `invalid_json`, `rate_limit`, `overloaded`, `server_error`, `connection_error`, `batch_expired`, `ollama_crash`, `oom`).
- `latency_s`: non-negative finite float in seconds, or `null` (batches emit `null` because batches carry no per-request latency).
- `usage`: API token usage dict or `null` (regex baseline emits `null`).

## Routing State to Polaris 3-Class Mapping

| WardGate `decision` (matches `policies/pas.rego`) | Polaris Decision Class | Meaning |
|---|---|---|
| `AUTO_STAGE` | `APPROVE` | Packet staged as meeting surrogate criteria |
| `CLINICIAN_REVIEW` | `DENY` | Not staged; routed to clinician review (zero automated denials) |
| `ABSTAIN_ESCALATE` | `ESCALATE` | Abstain / insufficient evidence / human review |
| Any invalid/error/timeout/refusal/truncation/ungrounded output | `FAILED` | Fail-closed; weight 5 in primary matrix |

## Trusted Prompt & Schema

- `get_system_prompt()` / `get_system_prompt_hash()`: single shared prompt across all 3 pathways (supports prompt caching).
- `get_response_schema()` / `get_response_schema_hash()`: unified strict JSON Schema (`additionalProperties: false`, all properties required, union `null` types, no unsupported `minimum`/`maximum`/`minLength`/`minItems`/`pattern` keywords) compatible with Anthropic `output_config.format` and Ollama structured decoding.
- `build_user_prompt(wire_case)`: wraps untrusted `note` inside `<note>...</note>` delimiters.

## Simplifications & Isolation Disclosures

- This adapter mirrors WardGate's published M2 `policies/pas.rego` rules rather than WardGate's M1 `generator/chaos.py` (`REJECTED`) labels or unmerged PR #25 `worker/` draft code.
- Because the wire object contains only `{case_id, pathway, note}`, `encounter_cancelled` and `urgent` are extracted from the note text, `cpt` is implied by `pathway`, and `payer_plan` / `verified` are enforced outside the model.
- `adapters/wardgate/` never imports `grader/` or fixture generator modules.
- Authorship caveat: the regex baseline rules in `regex_baseline.py` were written by the same agent that authored the synthetic templates; disclose this in the memo.
