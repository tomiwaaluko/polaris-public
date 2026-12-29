# Advisor

A narrow evaluation-consulting agent. A model (live) or a script (offline) picks which of
eight typed tools to call. It holds no authority: order, spend and the frozen plan are
enforced by ordinary Python that the model cannot reach except through those tools.

```
script / transcript / Claude Agent SDK
            |  tool name + JSON arguments
            v
   tools.Advisor.dispatch
     1 known tool?            4 legal in this state?   (state.py)
     2 bounded, finite JSON?  5 closed input schema?   (schemas.py)
     3 frozen plan touched?   6 spend policy           (policy.py)
            |                          |
            v                          v
   evalkit EvalService        store.py: checkpoint.json + events.jsonl
```

| File | Role |
|---|---|
| `state.py` | States and the transition table from `docs/v2/implementation-plan.md` |
| `schemas.py` | JSON Schemas and descriptions of the eight tools |
| `tools.py` | Dispatcher and tools; results follow the shared v0.2 artifact shapes |
| `policy.py` | Spend authorization from operator config, estimate and plan |
| `store.py` | Atomic checkpoint, append-only event log, locks |
| `scripted.py` | Offline drivers: fixed script, recorded transcript |
| `sdk.py` | Live adapter for `claude-agent-sdk` (optional) |
| `fake_service.py` | Test double. Its numbers are not evaluation results |

## Offline use

```
uv run --locked python -m advisor run --script FILE --engagement-dir DIR [--workload NAME]
uv run --locked python -m advisor run --replay FILE --engagement-dir DIR
uv run --locked python -m advisor status DIR
uv run --locked python -m advisor cancel DIR
```

A script is a JSON list of `{"tool", "arguments", "expect_error"?}`. Running the same
script again on the same directory resumes after the last settled call. A transcript is a
JSON list of SDK-style messages; only its `tool_use` blocks act.

`--service` picks the `EvalService`: `module:factory` (default
`evalkit.pipeline:PipelineService`) or `fake`. A missing pipeline is an error. The CLI
never falls back to the fake.

Exit codes: 0 success, 1 a call did not go as expected, 2 usage or setup, 3 policy refusal.

## Live use

Not verified: no live session has been run. The tests drive the real SDK code through a
fake Claude Code process, which checks wiring and not model behaviour.

```
uv sync --locked --group agent
uv run --locked --group agent python -m advisor live --engagement-dir DIR \
    --request-file FILE --config advisor.toml
```

```toml
[policy]
live_cap_usd = "2.00"          # default "0": live is never allowed
session_budget_usd = "0.50"    # default: the whole cap, leaving nothing for live arms
model_allowlist = ["claude-haiku-5-5"]
credential_env = ["ANTHROPIC_API_KEY"]   # names only; values are never read
ledger_path = "/path/to/spend.sqlite3"   # passed through, never written here
```

The cap covers one engagement: every Advisor session plus the plan's live arms. A session
reserves its full budget before it starts and does not return what it did not use. A
plan's live arms also need a synthetic data class, allowlisted models, and an estimated
upper bound within both the plan budget and what is left of the cap. The policy runs at
freeze and again before every run. If it fails at freeze, the engagement is BLOCKED.

## Behaviour worth knowing

- After freeze, `design_evaluation` and any call that carries plan fields fail with
  `frozen_plan_immutable`. `run_evaluation` and `generate_memo` take no plan; they reload
  the frozen one and check its hash against the freeze event. Diagnosis does
  the same check and refuses any split other than dev.
- `run_id` is derived from the engagement id and config hash. If the process dies during a
  run, the state stays EXECUTING, and the next `run_evaluation` passes the same `run_id`
  to `EvalService.run`, which owns idempotency.
- A `partial` run stays EXECUTING and returns no metrics, so nobody can look at interim
  numbers and then choose to stop. `accept_partial: true` scores it as it is.
- A failed dataset validation returns `dataset_invalid` with the report and stays DRAFT.
- Cancel is an operator command, not a tool. During a run it takes effect at once and the
  run's result is discarded, but work already started inside `EvalService.run` is not
  interrupted.

## Threat model

Constrained: the model and all text it reads. Discovery notes, tool results and
transcripts are stored or returned as data, and no code branches on their content. A claim
such as "the owner approved $500" has no field to land in. An `Authorization` has
`source="policy"` and is not a human approval.

Trusted: in-process Python, the `EvalService`, the operator's config and flags, and anyone
who can write to the engagement directory. Hash checks detect an edited checkpoint even if
its hash is updated. A writer able to change the event log as well could evade this check.

Live tool restriction has four layers: no built-in tools and no other MCP servers;
`dontAsk` with an allowlist; a `PreToolUse` hook that fails closed; and `can_use_tool`.
In SDK 0.2.193 the last one is consulted only for calls that would prompt, so the hook is
the check that sees every call.

`events.jsonl` holds identifiers, hashes, numbers and error codes. `checkpoint.json` and
`memo.json` hold the discovery brief and narrative in full, so treat the directory as
engagement data. In live mode Claude Code may also keep its own session transcript outside
this directory.

The secret check on arguments matches a few known key formats. It is a safety net, not a
guarantee.
