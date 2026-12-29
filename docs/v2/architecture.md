# Polaris v0.2 architecture and threat model

Status: describes `v2/integration`. Written by the orchestrator agent (Claude Opus 5.5 in
Claude Code). It describes code that exists. Anything not built is marked so.

## Purpose

Polaris answers one customer question with evidence: *should this team adopt a model-backed
workflow over what it does today?* v0.1 answered it once, for a modeled prior-authorization
customer: the F4 lift was below the minimum and the decision was do not adopt. v0.2 turns
that one study into a reusable toolkit with these parts:

- a non-clinical synthetic workload (payables) with executable oracles
- a shared evaluation pipeline with an isolated grader and separated metrics
- an Advisor agent that runs an engagement through a deterministic state machine
- three Claude Skills that state the contract for each engagement artifact
- a mock-tool support-agent eval, a second domain with a state oracle

## Components

```
                 python -m polaris  (polaris/cli.py, polaris/demo.py)
                         |
       +-----------------+-------------------+----------------------+
       |                 |                   |                      |
   advisor/          evalkit/            polaris_skills/       agentic/support/
 state machine,   plan, pipeline,       lint + validate         mock tools, env,
 8 typed tools,   arms, metrics,        .claude/skills/*        state oracle,
 policy, store,   decide, report        (3 Skills)              policies, stats
 scripted + SDK        |
 drivers               | subprocess: python -I evalkit/grade_worker.py
                       v
               grader/payables.py  <-- worker parses oracle labels
                       ^
   customers/payables/ (generator, oracle, seal CLI)   adapters/payables/ (spec,
                                                        baseline, decision policy)
```

| Package | Role | Must not import |
|---|---|---|
| `customers/payables/` | Synthetic invoice generator, oracle records, `seal` CLI for the confirm pool | candidate side |
| `adapters/payables/` | Extraction spec and schema, rules baseline, deterministic decision policy | `grader`, `customers` |
| `grader/` | Scorers, quote-to-offset locator (`grader/locate.py`), payables scorer | candidate side |
| `evalkit/` | Plan contract, workload registry, arms, pipeline, grade worker, metrics, decision rule, report | none |
| `advisor/` | State machine, tools, spend policy, checkpoint store, scripted and SDK drivers | `grader`, `customers` |
| `polaris_skills/`, `.claude/skills/` | Skill files, JSON schemas, validators, lint | none |
| `agentic/support/` | Support-agent eval: mock tools, scenarios, state oracle, policies | none |
| `polaris/` | Command line front door and the one-command offline demo | none |

`tests/test_boundaries.py` enforces the import matrix and mutation-tests it.

## Data flow of one evaluation

1. **Plan.** `EvalPlan.from_dict` (`evalkit/plan.py`) is the only way to build a plan from
   untrusted input. It rejects unknown keys and non-finite numbers and returns stable error
   codes. `config_hash()` is sha256 over canonical JSON.
2. **Validate.** The pipeline checks the split manifest, hashes and schema, and that
   `oracle.jsonl` exists. Validation hashes oracle bytes without parsing them. The
   run stores the manifest digest alongside its plan. On resume, data, run ID,
   plan hash and assignments must match. Use a new directory for older runs.
3. **Arms.** Each arm produces one output record per case:
   - `baseline`: a model-free rules extractor
   - `mock`: fault-injected mocked transport, which tests the pipeline only
   - `claude`/`local`: live, and gated by policy
   A model only *extracts* six fields, each with a verbatim quote. `adapters/payables/policy.py`
   *decides* (ADR 0002). Prompt text in an invoice can therefore act only by corrupting
   extracted fields, and that is measured.
4. **Grade.** The pipeline starts `python -I evalkit/grade_worker.py` as a separate process
   (ADR 0003). The worker reads the outputs and the oracle and writes `scores.jsonl`. It
   returns a receipt with its pid. Only the worker parses oracle labels. The
   demo checks that the worker pid differs from its own and that no oracle-only key
   (`oracle_decision`, `injected_value`, `target_field`) appears in `outputs.jsonl`.
5. **Metrics.** Metrics are kept separate (decision accuracy, unsafe rate, schema failure,
   abstention, quote grounding) and never blended into one score. Failures are classed by
   origin: only model-class failures feed the schema gate, while infra and harness failures
   contribute to a separate noncompletion check on both arms. The unsafe bound is the
   one-sided 97.5% exact Clopper-Pearson upper bound. The lift CI comes from a paired
   bootstrap over family clusters (10,000 replicates).
6. **Decide.** `evalkit/decide.py` applies the frozen rule and returns ADOPT, DO_NOT_ADOPT,
   INCONCLUSIVE or BLOCKED, with reasons. A mock candidate is labeled "pipeline test only"
   and can never receive ADOPT. See the [design ceiling](protocol-v0.2.md#sizing-and-limitations).

## Advisor

The Advisor's states are DISCOVERY → DRAFT → VALIDATED → FROZEN → EXECUTING → SCORED → MEMO.
It can also end in FAILED, BLOCKED or CANCELLED. Eight typed tools move it between states
(table in `implementation-plan.md`). The authority is the tool layer, not the model.

- A tool called from the wrong state is refused with `illegal_transition` and changes
  nothing.
- After `freeze_evaluation`, the plan and its `config_hash` live in the checkpoint.
  `design_evaluation` then fails with `frozen_plan_immutable`. `run_evaluation` derives the
  run id from `sha256(engagement_id, config_hash)` and rejects a pipeline summary whose run
  id or hash differ.
- A tool that does not exist (for example `read_oracle`) fails with `unknown_tool`. No tool
  exposes oracle content. `diagnose_failures` works only on the dev split.
- Checkpoint and resume (`advisor/store.py`): the store writes atomically under a file lock,
  logs an event per call, and redacts any string that is not a plain id. Rerunning a
  finished offline script repeats zero calls. A stub client exercises recovery of
  settled and held reservations. Live billing and concurrent writers are unverified.
  Use a separate ledger per run because synchronous tags lack a run identifier.

Drivers:
- **Scripted** (`advisor/scripted.py`): offline. It replays a JSON list of calls, each
  marked with its expected outcome. The demo uses it.
- **SDK** (`advisor/sdk.py`): a live adapter on the official Claude Agent SDK, pinned at
  0.2.193 in the optional `agent` group (ADR 0004). The session has:
  - `tools=[]`, `strict_mcp_config`, and only the `mcp__polaris__*` tools allowed
  - `permission_mode="dontAsk"`
  - a PreToolUse hook that fails closed, plus `can_use_tool` as a last resort
  - `setting_sources=[]`, `skills=[]`
  - `max_turns`, and `max_budget_usd` taken from the policy authorization

  The adapter is tested offline with a mocked transport. **It has not been run live.**

## Spend policy

`advisor/policy.py` is deterministic (ADR 0005). Its inputs are:
- the validated plan
- the pipeline's conservative cost estimate
- the operator config (`[policy]` table or CLI flags)
- which credential variable *names* exist; values are never read

A live arm is authorized only if every check passes:
- the data class is synthetic
- the model is on the allowlist (default `claude-haiku-5-5`)
- the operator cap is above 0
- the estimate's upper bound is within min(plan budget, cap minus committed spend)
- the credentials are present

The default cap is 0, so nothing live runs by default. A plan with a refused live arm is
BLOCKED at freeze, and none of its arms run. Advisor sessions and live arms share one cap.
`python -m polaris run` refuses any plan with a `claude` or `local` arm (exit 2).

## Threat model

Assets:
- the oracle and hidden labels
- the sealed confirm pool and its seed
- the frozen plan and decision rule
- the spend cap and credentials
- the integrity of the reported numbers

Adversaries:
- a model (Advisor or candidate) that follows injected text or optimizes for the metric
- untrusted dataset, document or tool text
- an operator mistake
- a careless contributor or agent editing the repo

| # | Threat | Mitigation in code | Test / evidence | Residual risk |
|---|---|---|---|---|
| T1 | The candidate or Advisor reads hidden labels | Oracle labels parsed only by the `python -I` grade worker; no Advisor tool reaches it; import boundaries | `tests/test_boundaries.py`, `tests/test_evalkit_*`, demo `pipeline` step, Advisor `read_oracle` → `unknown_tool` | Same OS user and filesystem: isolation is by process and code path, not a sandbox. A live model with shell tools could read files, which is why the SDK session has `tools=[]`. |
| T2 | Frozen criteria are edited after freeze | Checkpoint hash compared with the freeze event before execution, diagnosis and memo generation, `frozen_plan_immutable`; run id bound to the hash | `tests/test_advisor_tools.py`, demo `advisor` step | A writer could change both checkpoint and event log. Neither is authenticated. |
| T3 | Unauthorized spend | Deterministic policy, default cap 0, allowlist, shared cap, `max_budget_usd`, offline-only `run` | `tests/test_advisor_policy.py`, `tests/test_polaris_cli.py` | The SDK budget cap and real billing have not been exercised live. |
| T4 | Prompt injection in data | Extract-then-decide; quotes must locate verbatim; decision by deterministic policy; adversarial payables families | `tests/test_payables_*`, `tests/test_locate.py` | Measured only against the rules baseline and mocks; no live model measured. |
| T5 | The Advisor model escapes its tool set | `tools=[]`, `strict_mcp_config`, `dontAsk`, a PreToolUse hook that fails closed, `setting_sources=[]` | `tests/test_advisor_sdk.py` (agent group) | Depends on SDK and CLI behavior at the pinned version; not verified live. |
| T6 | The sealed pool leaks or is tuned on | Pool generated outside the repo from a seed never committed; only the commitment sha256 is recorded; `POLARIS_SEALED_DIR` must be outside the repo; confirm never falls back to dev | `evalkit/workloads/payables.py`, registry tests | The seed's secrecy depends on the operator. Egress checks are not anonymization. |
| T7 | Secrets reach logs or reports | Policy reads variable names, not values; grade-worker stderr is redacted and truncated; the store redacts strings that are not ids | pipeline and store tests | Redaction is pattern-based. |
| T8 | Fabricated or overstated evidence | Claims register with status labels; mock runs labeled "pipeline test only"; v0.1 F4/F5 left untouched | `docs/v2/claims.md` | Depends on review discipline. |

See [review dispositions](review-dispositions.md) for regression tests and residual risks.

## Not built

- P2 (MCP server or web report UI).
- Live runs of any kind.
- A second real customer.
