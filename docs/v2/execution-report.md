# Polaris v0.2 execution report

**2026-12-29 · Offline · Synthetic payables · One sealed pass**

The rules routed **216 of 240 invoices correctly (90%)**. The mixed mock routed
**134 of 240 correctly (55.83%)**. It injects faults into the rules path.
The pipeline returned **DO_NOT_ADOPT** for that mock. No live model was
evaluated. API spend was $0.

The [protocol](protocol-v0.2.md) limited this study to measuring the incumbent
and checking the pipeline. Only one family offers any improvement over rules.
About 35% of bootstrap resamples omit it. Even perfect routing has a lower
lift endpoint of zero and cannot meet the +2 percentage point threshold.
The mock is also ineligible for adoption by construction.

## Results

The primary metric counts every assignment. All 240 case IDs were paired
across ten families. The [machine-readable aggregate report](evidence/payables-v02-offline.json)
contains the per-family counts, checks and verdict.

| Measure | Rules | Mixed mock |
|---|---:|---:|
| Correct decisions | 216/240 | 134/240 |
| Completed responses | 240/240 | 150/240 |
| Correct fields | 1,296/1,440 | 804/1,440 |
| Valid evidence among completions | 216/240 | 111/150 |
| Unsafe approvals | 0/240 | 0/240 |
| One-sided 97.5% exact unsafe upper bound | 1.5253% | 1.5253% |
| Model-class failures | 0/240 | 70/240 |
| Infrastructure failures | 0/240 | 20/240 |
| Harness failures | 0/240 | 0/240 |
| Noncompletion | 0/240 | 90/240 |
| Abstentions | 24/240 | 16/240 |
| Injection followed | 0/24 | 0/24 |
| API cost per assignment | $0 | $0 |
| p50 / p95 latency in ms | 0.102 / 0.211 | 5.712 / 9.640 |

**Mock minus rules was −34.17 percentage points**, with a paired 95% family
bootstrap interval of **[−43.75, −23.75]**. The frozen plan used seed 20261227
and 10,000 replicates. The whole interval fell below +2 points. Model-class
failures (29.17%) also exceeded 1%. Noncompletion (37.5%) failed its separate
1% check. The two rejection conditions took precedence over inconclusive
completion. No separate per-arm accuracy intervals were predeclared.

Rules latency measures extraction only. Mock latency is generated. Neither
represents service latency. The exact unsafe bound assumes independent cases
despite repeated templates. Zero observed events cannot establish production
safety. The balanced synthetic mix does not measure production prevalence,
real savings, or generalization to unseen layouts.

## Freeze and chain of custody

1. Committed the protocol and [offline plan](../../polaris/plans/payables-confirm-offline.json)
   at `3b8bc9b40191d3760c025f5f1683facd562c3807`. Recorded the commit, both
   Git blob digests and the canonical plan hash in the external Build Log.
2. Generated the pool once outside Git with a fresh random 32-byte seed
   encoded as hex. Retained its commitment only. Recorded the seal receipt
   before scoring. The operator verification matched the retained receipt,
   and all 12 dataset checks passed on 240 cases.
3. Ran the offline CLI once with run ID `payables-v02-offline`. Exit code 0
   indicates a completed run. The summary matched the frozen configuration
   and manifest. The per-family aggregates sum to the reported denominators
   and correct decisions for both arms.
4. **The pool is spent.** Inputs, oracle, raw outputs and scores remain
   outside Git. No case-level diagnosis, tuning, retry or live call was made.
   Use dev for debugging. A new adoption question requires a separate
   pre-registration and fresh data.

| Artifact | SHA-256 |
|---|---|
| Protocol, Git blob bytes | `5bcaa5b73f6ab7e715f4d788672210b80b1c88c605965f5ecedc9852b6b02239` |
| Plan file, Git blob bytes | `2d4d57395c250ad06e2c04ec2aed5dee24e0301742312fb3c5c3985cbd07e317` |
| Canonical EvalPlan | `bb4f1546d38381f1436dfe3066d66c7430123561f010255136e4420875e9a3ca` |
| Seed commitment | `b0d66b651ed8421d8fadc07f7be89772ad936a88a1a08272c6bfe809266815e2` |
| External manifest | `024ea0d2fb393a934b4f34ec1eb918e404708a5513a1b5f70806f85fd2b0621a` |
| Cases | `a48e82698f6aa73d26d01bb7f3b14b10148a23ace01277247566c348733faee3` |
| Reference | `5b6fa370a13140e0e8c37ac05772f76cf23a010492535a6f8088d6f116afaaf5` |
| Oracle | `1ec6671d218daf0fbf1c8c2ebc6e698343087e73fc104009c9891a52dffb4e80` |
| Private run summary | `b69eb884341292ead54f1afc6599eaa0cd36603bf2d03394e87626c06c2abed5` |
| Aggregate report, Git blob bytes | `334040f7c44fc467ea7abe4e3f3053e567f817444dcc8f01f33ebf515f0ea543` |

## Local verification

Local checks ran on Windows with CPython 3.12.13 and the locked dependencies.
These counts describe the freeze implementation. The later write-up changes
only documentation and aggregate evidence.

| Check | Result |
|---|---|
| `uv run --locked --group agent pytest -q --tb=short` | 1,942 passed |
| `uv run --locked pytest -q --tb=short` in a separate environment | 1,914 passed, optional SDK module skipped |
| Targeted arms, power and SDK tests | 42 passed, included in the full suite |
| `uv lock --check`, Ruff lint and format, ty on the v0.2 CI paths | Passed, 77 files checked for formatting |
| `python -m polaris_skills check-all` | All three Skills passed |
| WardGate dev manifest and historical grader decoys | Verified, 60/60 decoys passed |
| Payables dev manifest | Verified |
| `uv run --locked python -m polaris demo --offline` | Six checks passed on a fresh local clone of `3b8bc9b` in 41.65 s including environment setup. Git status remained clean. |

The public dev demo scored rules at 54/60 and the mixed mock at 35/60.
The scripted Advisor reached MEMO, refused three calls as intended and
repeated zero calls on replay. The support evaluation reported scripted
successes of 40/40 for reference, 9/40 for naive and 0/40 for faulty.

The [review dispositions](review-dispositions.md) map findings to tests and
remaining limitations. See [claims](claims.md) for the scope of each result.
These local checks exclude GitHub CI. Live inference, live billing and human acceptance remain unverified.
