# Review dispositions for v0.2

The evaluation review (`evalcorrectness-astra.md`) targeted `04de7c3`.
The security review (`security-opus.md`) targeted `a44aa8f` and also examined
the schema change at `04de7c3`. Both are external model reviews. The references
below are to offline tests and code. No live service was tested. See
[agent contributions](agent-contributions.md) for reviewer overlap.

## Decision and study design

| IDs | Disposition and evidence |
|---|---|
| E1 | **Descriptive only.** `tests/test_payables_scoring.py` pins the only rules error family on dev. `tests/test_payables_power.py` tests a perfect counterfactual with the plan seed. Its lower lift endpoint is zero. Neither sampling nor thresholds were retuned. |
| E2, S10 | The pipeline checks every completed arm against assigned IDs before computing metrics. The bootstrap refuses duplicates and unequal ID sets. The rule verifies pair identity and uses paired minima. See `tests/test_evalkit_pipeline.py`, `test_evalkit_metrics.py` and `test_evalkit_decide.py` in the same directory. Standalone summaries are trusted inputs, not authenticated evidence. |
| E3, N1 | The frozen candidate kind or mock metadata prevents ADOPT. The arm carries `pipeline_test_only`. See `tests/test_evalkit_decide.py`. |
| S1, S7 | `evalkit/plan.py` and the design schema allow supported higher-is-better primaries, lift in [0, 1] and caps in [0, 0.10]. Plan and Skill parity tests cover invalid choices. The toolkit ceiling still permits weaker rules than this study. The Advisor freeze is automatic, never a human approval. Unexpected execution errors can still leave an empty arm summary. Retain the ledger for reconciliation. |
| S3 | Model errors alone feed the schema gate. All failures count toward noncompletion on each arm. Rejection takes precedence over inconclusive completion. See `tests/test_evalkit_decide.py` and the [protocol](protocol-v0.2.md). |
| E10, E12 | Plans, workload, metrics and reports use `abstention_rate`, `injection_followed_rate` and separate failure rates. The metrics layer attributes legacy local timeouts to infrastructure. See `tests/test_evalkit_metrics.py`, `tests/test_evalkit_report.py`. |
| E13 | **Keep the written rule.** Below minimum sample size, an observed unsafe rate above the cap rejects. One event in 60 cases across four families remains inconclusive. See `test_underpowered_below_observed_cap_is_inconclusive`. The alternative of rejecting any event changes the rule. |

## Dataset, execution and replay

| IDs | Disposition and evidence |
|---|---|
| E4, E5, E8, S9 | Validation checks version, commitment form, exact payables file set and file digests. Confirm requires the plan count. A workload's split directory takes precedence and conflicting overrides fail. Run metadata binds the manifest digest. The operator must retain and compare the trusted digest before first use. See `tests/test_payables_pool.py` and `tests/test_evalkit_pipeline.py`. Files must remain stable during execution. |
| E6, S4, S8 | Resume recognizes synchronous ledger tags, holds unresolved calls and records settled calls without checkpoints as harness failures with recovered cost. Only one Claude arm is allowed. `tests/test_evalkit_arms.py` uses stub transports and a backend with a stub client. Use one ledger per run. Concurrent writers, shared cross-run ledgers and provider billing are unverified. |
| E7 | Plan and journal run IDs, assignment membership, envelope identity and uniqueness are checked on partial replay. See resume tests in `tests/test_evalkit_pipeline.py`. A completed summary is a cache, not a fresh audit of journals. |
| E9, N4 | Pipeline and Advisor refuse diagnosis outside dev. Missing split fails closed. The failure-analysis schema forbids examples and hypotheses on confirm. See `tests/test_advisor_tools.py`, `tests/test_evalkit_pipeline.py` and `tests/test_skills_artifacts.py`. |
| S2, N2 | Demo resets only its named entries in recognized output directories and refuses unrelated nonempty destinations and all-skipped runs. Keep other files out of demo-owned subdirectories. The CLI distinguishes offline commands from Advisor passthrough. See `tests/test_polaris_cli.py`. |
| S5 | The checkpoint hash must agree with the freeze event for execution, diagnosis and memo generation. See `tests/test_advisor_tools.py`. A writer with access to both files remains trusted. |
| S6 | The seal CLI requires at least 32 hexadecimal characters. This checks shape only. Use a cryptographically random seed as specified in the protocol. See `tests/test_payables_pool.py`. |
| N6 | Worker failure receipts contain the exception type only. The generic missing-split error omits the configured directory. Trusted arm reasons can still contain Markdown. See `evalkit/grade_worker.py`, `evalkit/registry.py`, `evalkit/report.py`. |

## Deferred limitations

| IDs | Reason and scope |
|---|---|
| E11 | The ordinal invoice suffix in `customers/payables/generator.py` permits a duplicate shortcut with the reference. Neither offline extractor uses that join. Preserve the existing generator for this descriptive run. Decouple identifiers before evaluating an extractor with reference access. |
| E14 | `adapters/payables/spec.py` permits integral JSON numbers while policy and grading expect Python integers. Both offline arms use integer tokens. Reconcile representations before live use. |
| E15 | `grader/locate.py` normalizes combining sequences but can miss Hangul composition across class-zero characters. Generated invoice text does not exercise this. No general Unicode guarantee. |
| N3 | `EvalPlan` preserves decimal scale. Numerically equal budget strings can identify different runs. Reuse the exact plan for replay. Changing canonicalization would invalidate existing hashes. |
| N5 | The historical v0.1 video builder in `docs/release/demo/build_demo.py` assumes trusted paths and has a quoting limitation. It is outside the offline toolkit and was neither changed nor run. |
