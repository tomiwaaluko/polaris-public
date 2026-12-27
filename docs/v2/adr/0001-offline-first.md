# ADR 0001: v0.2 is offline-first; live paths are built and gated, not run

Status: accepted (2026-12-27, orchestrator agent decision; not owner approval)

## Context
No API credentials are present and no live budget is authorized for this mission. The
v0.1 ledger cap ($10) records a past study's limit and is not authority to spend.

## Decision
Every component runs end to end without a network call: baseline (model-free) arms,
a fault-injected `mock` arm for pipeline testing, scripted and replayed Advisor
sessions. Live arms (`claude`, `local`) and the live Advisor are implemented behind a
deterministic policy gate whose default cap is $0, so they are refused unless an
operator configures a cap and credentials exist.

## Consequences
- The release can be verified from a clean checkout with no secrets.
- No model-quality claim about Claude is made by v0.2. Live paths are `not-verified`
  in `claims.md` until a separately authorized run.
- `mock` arm numbers test the harness only and are never reported as model results.
