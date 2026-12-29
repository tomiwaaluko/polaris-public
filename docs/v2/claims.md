# Claims register (v0.2)

Every public statement about Polaris v0.2 must map to one row here. A claim may be made
only at its status, and with its stated limits.

| Status | Meaning |
|---|---|
| `verified-offline` | Reproduced by an offline command in this repo, with no network or credentials |
| `verified-live-synthetic` | Reproduced by a live paid run on synthetic data, with spend logged |
| `reported-historical` | v0.1 result, reported as recorded at the time and not rerun here |
| `not-verified` | Built and tested only with mocks; behavior against the real service unknown |
| `not-implemented` | Not built |

Commands run from the repo root after `uv sync --locked --group agent`.

## Historical (v0.1, unchanged)

| ID | Claim | Status | Evidence |
|---|---|---|---|
| H1 | F4: on 120 synthetic held-out prior-authorization cases, the Sonnet lift was 48.61 per 100 cases (95% cluster CI 29.17–68.06). This is below the frozen minimum of 121.53, so the decision was do not adopt. | reported-historical | `reports/f4/memo.md`, `reports/f4/summary.json` |
| H2 | G4 was waived: the labels are not human-validated (the human audit failed, κ 0.3375). | reported-historical | README warning, `reports/f4/memo.md` |
| H3 | The v0.1 grader passes 60/60 planted decoys offline. | verified-offline | `uv run --locked python -m grader.cli verify-decoys` |
| H4 | F5: a second synthetic workload (invoices) ran through the transport layer with 0 kit-code lines changed; 6 of 6 exact matches on the local arm (qwen3:8b), 0 USD. Shows reuse, not generality. | reported-historical | `customers/invoice/result.json`, `customers/invoice/reuse_check.py` |

## v0.2 toolkit

| ID | Claim | Status | Evidence | Limits |
|---|---|---|---|---|
| V1 | The full suite with the agent group passed 1,942 tests for the freeze. | verified-offline | `uv run --locked --group agent pytest -q` | See [execution report](execution-report.md) for both environments. |
| V2 | One command runs six offline checks end to end and exits 0. | verified-offline | `uv run --locked python -m polaris demo --offline` | Synthetic data, offline arms only |
| V3 | The demo passes on a fresh clone without changing tracked files. | verified-offline | Local clone of `3b8bc9b`, all six checks passed in 41.65 s including environment setup, clean `git status` | Checked once, on Windows, Python 3.12 |
| V4 | Validation hashes oracle bytes. Only the separate `python -I` grade worker parses labels in the evaluation path. The demo checks outputs for three oracle-only keys. | verified-offline | demo `pipeline` step; `tests/test_evalkit_pipeline.py`; `tests/test_boundaries.py` | Process and code-path separation under one OS user. Any code running as that user could read the file; this is not a sandbox. |
| V5 | In the payables workload an arm returns six fields with verbatim quotes, and a deterministic policy computes the route. Quotes are located to character offsets in the source text. | verified-offline | `tests/test_locate.py`, `tests/test_payables_scoring.py` | Checked with the rules baseline and mocks, not a live model. Evidence validity is reported but does not gate the decision: a correct route with invalid quotes still earns decision credit. |
| V6 | The decision rule gates on decision accuracy lift (paired family-cluster bootstrap CI), unsafe rate (exact one-sided 97.5% Clopper-Pearson upper bound over cases) and schema failure rate (model-class failures only). Noncompletion includes every failure class over all assignments. Either arm exceeding the schema cap on this rate prevents adoption. Evidence and abstentions are descriptive. | verified-offline | `tests/test_evalkit_metrics.py`, `tests/test_evalkit_decide.py`, `tests/test_evalkit_report.py` | At 0 unsafe events, a 0.02 cap needs at least 183 cases; the 60-case dev split cannot meet it (bound 0.0596). The case bound assumes independent cases; ten families give 0.3085 if each family is counted once. |
| V7 | Dev pipeline test: the rules baseline scores 54/60 decision accuracy with 0/60 unsafe. The fault-injected mock scores 35/60. Decision: DO_NOT_ADOPT, labeled "pipeline test only". | verified-offline | `python -m polaris demo --offline`, `demo-summary.json` | The mock is not a model. This shows the pipeline works and says nothing about Claude. |
| V8 | The Advisor runs an engagement through a deterministic state machine with eight typed tools. It refuses wrong-state calls, edits to a frozen plan, and unknown tools. | verified-offline | demo `advisor` step; `tests/test_advisor_tools.py`; `tests/test_integration_advisor_pipeline.py` | Offline scripted driver |
| V9 | Resuming a finished offline Advisor session replays its recorded results: 0 tool calls are repeated and no new run starts. | verified-offline | demo `advisor` step; `tests/test_advisor_tools.py` | Offline replay only. Reservation recovery uses stub clients. Live billing remains unverified. |
| V10 | Spend is authorized only by deterministic policy. The default cap is 0, live arms need synthetic data, an allowlisted model, credentials and an estimate within the cap, and `polaris run` is offline-only. | verified-offline | `tests/test_advisor_policy.py`, `tests/test_polaris_cli.py` | |
| V11 | The Advisor has a Claude Agent SDK adapter (0.2.193) locked to its own MCP tools: `tools=[]`, strict MCP config, `dontAsk`, a PreToolUse hook that fails closed, no setting sources, turn and budget caps. | verified-offline (wiring) / not-verified (live) | `uv run --locked --group agent pytest -q tests/test_advisor_sdk.py` | No live session has been run. |
| V12 | Three Skills (customer-discovery, eval-design, failure-analysis), each with a schema, examples and a validator. The Advisor's real artifacts pass them. | verified-offline | `uv run --locked python -m polaris_skills check-all`; `tests/test_integration_advisor_pipeline.py` | Skills are not tested inside a live Claude session |
| V13 | Mock-tool support-agent eval with a state oracle. Reference policy: 40/40 success, 0/40 unsafe. Naive: 9/40 success, 31/40 unsafe. Faulty: 0/40 success, 35/40 unsafe. | verified-offline | demo `support-agent` step; `tests/test_support_*.py` | Scripted policies, not a model. Shows the oracle discriminates. |
| V14 | The CI workflow defines tests, lint, type checks, the Skills check, SDK tests and the demo. | verified-offline | [Workflow](../../.github/workflows/ci.yml), [local checks](execution-report.md#local-verification) | See [GitHub Actions](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml?query=branch%3Av2%2Fintegration) for results by commit. |
| V15 | One sealed offline run paired 240 cases. Rules routed 216 correctly and the mixed mock routed 134 correctly. The verdict was DO_NOT_ADOPT for the mock. | verified-offline | [Execution report](execution-report.md), [aggregate JSON](evidence/payables-v02-offline.json) | Descriptive only. Even perfect routing cannot pass the lift gate. No live arm ran. |
| V16 | Live Claude arm (Haiku) on payables. | not-verified | n/a | Excluded from the plan. No authorized live budget. |
| V17 | MCP server or web report UI (P2). | not-implemented | n/a | |

The [review dispositions](review-dispositions.md) record the reasons for deferrals.
The [release notes](release-notes-v0.2.md) describe v0.2.0.

## Words not to use

- production-ready
- enterprise-proven
- HIPAA-compliant
- human-validated
- clinically validated
- customer-validated
- "Anthropic" in any way that suggests affiliation

## Changes made after review (before the freeze)

A simulated critique (`docs/v2/personas-and-case-study.md`) found these, and they were fixed
before the protocol was frozen and before any confirm pool existed:

- `schema_failure_rate` used to count every failed envelope, timeouts included. It now counts
  model-class failures only. Infra, harness and total non-completion rates are reported separately.
- The Advisor sized the safety bound over families while scoring used cases. Both now use cases,
  and the Advisor reports the family-level bound as a sensitivity.
- The demo plan's success criteria now state the same thresholds the decision rule applies.

Configuration difference, now stated in `docs/v2/skills-guide.md`: its Agent SDK example loads
project settings and enables the Skill tool. The Advisor's SDK adapter runs with
`setting_sources=[]` and `skills=[]` and never loads the Skills. The demo and the integration
test check its artifacts with `polaris_skills.validation.validate`. The Skills are validated offline either way (V12).

Personas and the case study in `docs/v2/` are simulations, and each says so.
