# Polaris v0.2 implementation plan and task DAG

Status: working plan, written 2026-12-27 by the orchestrator agent (Claude Opus 5.5 in
Claude Code). Agent decisions are agent decisions; nothing here is owner approval.

## Baseline (measured 2026-12-27 on public main `17b5539`, Python 3.12.13, uv)

| Check | Result |
|---|---|
| `uv run --locked pytest -q` | 667 passed, exit 0 |
| `uv run --locked python -m grader.cli verify-decoys` | 60/60 PASS, exit 0 |
| `uv run --locked python -m customers.wardgate.cli verify-manifest --dev-only` | OK, exit 0 |
| `uv run --locked ruff check .` | 948 pre-existing findings (not gated; new code is gated) |
| `uv run --locked ty check` | 60 pre-existing diagnostics (not gated; new code is gated) |

Live API: no credentials are present and no live budget is authorized, so v0.2 is
**offline only**. Every live path is built, gated and tested offline, and is listed
as `not-verified` in `claims.md`.

## Scope decisions

- v0.1 (F4 clinical study, F5 invoice reuse) is historical and is not edited.
- New evidence uses a non-clinical workload, **payables** (synthetic invoice triage):
  a model *extracts* fields with exact quotations; a deterministic customer policy
  *decides*; a separate grader compares the result with oracle records produced
  from the generator's structured truth. Extraction and decision are separate by
  construction, so an injected "approve this" can only act by corrupting extracted
  fields, which is measured.
- The Advisor is a narrow agent over eight typed tools. The tool layer and the state
  machine are authoritative; the model (live) or a script (offline) only picks calls.

## Packages and ownership

| Path | Owner (workstream) | May import |
|---|---|---|
| `grader/locate.py` | orchestrator (A2) | `grader` only |
| `evalkit/plan.py`, `evalkit/workload.py` | orchestrator (contracts, frozen) | `polaris_runner.contract` |
| `customers/payables/` | A: generator, truth, oracle, sealed-pool tool | stdlib, `customers` |
| `adapters/payables/` | A: spec, schema, baseline extractor, decision policy | `polaris_runner`, `adapters` |
| `grader/payables.py` | A: scorer (implements `Scorer`) | `grader` |
| `evalkit/` (rest) | D: registry, pipeline, grade worker, metrics, decide, report, events | all |
| `advisor/` | B: state, tools, permissions, store, scripted driver, SDK adapter, CLI | `evalkit` (never `grader`, `customers`) |
| `.claude/skills/` | C: customer-discovery, eval-design, failure-analysis | n/a |
| `agentic/support/` | P1-B: mock-tool support agent eval | stdlib |
| `polaris/` (`python -m polaris`) | orchestrator: CLI front door | all drivers |
| `docs/v2/` | orchestrator + reviewers | n/a |

Import boundaries are enforced by `tests/test_boundaries.py` (matrix + mutation tests).

## Contracts (frozen at Gate 0)

### Plan (`evalkit/plan.py`)
`EvalPlan.from_dict` is the only way to construct a plan from untrusted data. It
rejects unknown keys at every level and returns stable error codes. `config_hash()`
is sha256 of canonical JSON. Arm kinds: `baseline` (model-free), `mock` (fault-injected
mocked transport, used only to test the pipeline, never reported as a model result),
`claude` and `local` (live; need policy authorization and credentials).

### Workload (`evalkit/workload.py`)
Candidate side `Workload`: `info()`, `cases(split)`, `engagement_spec()`,
`baseline(case)`, `decide(case, response)`. Grader side `Scorer.score(case, output,
oracle) -> CaseScore`. Only the grader worker parses oracle labels. Validation hashes file bytes.

### Output record (one line per arm x case in `outputs.jsonl`)
```json
{"run_id": "...", "arm": "rules", "case_id": "...", "envelope": {<polaris_runner Envelope>},
 "decision": "auto_approve" | ... | null, "located": {"<field>": {"status": "found", "start": 0, "end": 5}}}
```

### Advisor tools (JSON in, JSON out; `{"ok": false, "error": {"code", "message"}}` on failure)

| Tool | Allowed from state | Result | Moves to |
|---|---|---|---|
| `create_engagement` | (none) / DISCOVERY | discovery brief (customer-discovery schema) | DISCOVERY |
| `design_evaluation` | DISCOVERY, DRAFT | draft plan + assumptions (eval-design schema) | DRAFT |
| `estimate_cost` | DRAFT, VALIDATED | conservative preflight, ledger remaining | (same) |
| `validate_dataset` | DRAFT | manifest/schema/leakage report, no labels | VALIDATED |
| `freeze_evaluation` | VALIDATED | config hash, policy decision | FROZEN or BLOCKED |
| `run_evaluation` | FROZEN (or EXECUTING for resume) | run id, status, aggregate metrics | EXECUTING -> SCORED / FAILED |
| `diagnose_failures` | SCORED | failure report (failure-analysis schema), dev only | (same) |
| `generate_memo` | SCORED | deterministic decision + memo path | MEMO |

Any state may move to CANCELLED by operator action. A call from the wrong state is
refused with `illegal_transition` and changes nothing.

## Task DAG

```
G0 baseline+contracts (done) ──┬─> A: payables workload ──┐
                               ├─> B: advisor core (fake workload until A) ─┐
                               ├─> C: skills (needs tool schemas above) ────┤
                               └─> P1-B: support-agent eval (independent) ──┤
A ──> D: evalkit pipeline (registry, grade worker, metrics, decide, report) ─┤
                                                                             v
            Integrate in order A -> D -> B -> C, QA after each merge (Gate 2)
                                                                             v
      v0.2 protocol frozen (Gate 3) -> offline confirmatory run (baseline arms;
      live arm BLOCKED: no authorized budget) -> clean-checkout demo, red team,
      claims audit (Gate 4) -> docs, release notes (Gate 5)
```

| ID | Pri | Task | Gate evidence |
|---|---|---|---|
| A1 | P0 | Boundary matrix + mutation tests | `pytest tests/test_boundaries.py` |
| A2 | P0 | Quote-to-offset locator | `pytest tests/test_locate.py` |
| A3 | P0 | Payables generator, oracle, policy, baseline, scorer, adversarial set, metamorphic tests | `pytest tests/test_payables_*.py` |
| A4 | P0 | v0.2 protocol frozen before any confirmatory run | `docs/v2/protocol-v0.2.md` + hash in log |
| D1 | P0 | Shared pipeline, grade worker isolation, separated metrics, decision rule | `pytest tests/test_evalkit_*.py` |
| B1 | P0 | Advisor state machine, tools, permissions, checkpoint/resume, budget | `pytest tests/test_advisor_*.py` |
| B2 | P0 | Agent SDK adapter (optional `agent` group), offline wiring tests | `pytest tests/test_advisor_sdk.py` with group |
| C1 | P0 | Three Skills with schemas, examples, validation and adversarial tests | `python -m polaris skills validate` |
| E1 | P0 | `python -m polaris demo --offline` end to end | demo smoke test, clean checkout |
| E2 | P0 | CI: tests, decoys, manifest, skills, demo smoke, targeted ruff/ty | workflow file |
| E3 | P0 | claims register, agent contributions, study guide, README v0.1/v0.2 | docs review |
| D2 | P1 | Invoice v0.1 fixture through shared pipeline (reuse scope report) | tests |
| P1B | P1 | Mock-tool support agent eval with state oracle | tests |
| P1C | P1 | Redacted structured events, fault injection examples | tests |
| P2 | P2 | MCP server / static report UI | only if core gates pass |

Cut order if time runs out: P2, then P1-B, then D2. Never cut A, B, C, E1.
