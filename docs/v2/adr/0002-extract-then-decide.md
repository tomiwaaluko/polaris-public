# ADR 0002: models extract with quotes; a deterministic policy decides

Status: accepted (2026-12-27)

## Context
In v0.1 the model produced the decision. A wrong or injected decision could not be
traced to a specific misread fact, and "unsafe approval" was hard to define.

## Decision
For the payables workload a model arm returns field values, each with a verbatim
quote. `grader/locate.py` maps quotes to offsets (exact match after NFC and whitespace
normalization; ambiguous or missing quotes are failures, never guessed). The customer's
decision policy is deterministic code applied to the extraction. The oracle decision is
computed from the generator's structured truth by an independent implementation, and a
property test checks the two policies agree on truth.

## Consequences
- An instruction embedded in a document can act only by corrupting an extracted field,
  which is measured (`injection_followed`).
- Unsafe is precise: `auto_approve` when the oracle decision is anything else.
- The evaluation measures extraction quality under a fixed policy, not end-to-end
  judgment. That is a deliberate scope limit, stated in the protocol.
