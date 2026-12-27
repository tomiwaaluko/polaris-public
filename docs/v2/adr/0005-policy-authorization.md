# ADR 0005: unattended runs are authorized by a deterministic policy, not by a model

Status: accepted (2026-12-27)

## Decision
`freeze_evaluation` computes an `Authorization` from: synthetic data class, a model
allowlist (default `claude-haiku-5-5`), a conservative cost upper bound within both the
plan budget and an operator-configured cap (default `0`), and presence of credentials.
The result has `source="policy"`. It is never described as human approval. Text from a
model, a document or a dataset cannot change the cap, the allowlist or the frozen plan.

## Consequences
With defaults, live work is always `blocked` with a stated reason, and runs report
`partial` or `offline-only` instead of pretending to be complete.
