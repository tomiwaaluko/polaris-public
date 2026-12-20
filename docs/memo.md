# Decision memo: is the cloud option worth it for WardGate's prior-authorization workload? (synthetic)

> **Template.** The confirmatory held-out pass (F4) has run. Its generated memo is [`reports/f4/memo.md`](../reports/f4/memo.md), written by `analysis.memo` from `reports/f4/summary.json`, with Tomiwa's recommendation and the exploratory AI-review checks from `reports/f4/review.json`. Every result below reads `PENDING` until the analysis script fills it from committed results. A cell the script did not produce stays `PENDING`; nobody types a number into this file by hand.
>
> **G4 waived: labels not human-validated (human audit failed, kappa 0.3375)**
>
> Polaris modeled a prior-authorization customer. All data is synthetic. The decision rule this memo applies was decided by the agent overnight, not reviewed by Tomiwa.

| Item | Value |
|---|---|
| Customer | Suncoast Regional Health (synthetic), from WardGate's design. See [discovery](discovery.md). |
| Pre-registration | [`docs/preregistration.md`](preregistration.md), id `prereg-2026-12-19-wardgate-cloud-option-v2` ([Amendment 1](preregistration.md#amendment-1-gate-g4-waived-not-passed), commit `d973f3b`); version 1 Stage A freeze commit `cc67a2d` |
| Stage B addendum | [`docs/stage-b-addendum.md`](stage-b-addendum.md), approved by Tomiwa and committed as `f135588` (gate G5 met) |
| Predicted winner and why | TODO (Tomiwa) |
| Memo generated from | commit `PENDING`, results path `PENDING` |

## 1. Recommendation

`PENDING`. The analysis script picks exactly one row of the [outcome table](preregistration.md#what-the-memo-says-in-each-outcome) by checking the rows in order and taking the first that applies. The only sentences this section may contain are those in that table:

- **NOT RUN:** no recommendation. The confirmatory pass did not happen, because `PENDING reason`.
- **CANNOT-MEASURE:** no recommendation. `PENDING: what broke and what would be rerun`.
- **No room for lift:** do not use the cloud model for this workload. The local reconstruction made no weighted errors on dev.
- **Lift interval below zero:** do not use the cloud model for this workload. The local reconstruction did better on this data.
- **Lift interval includes zero:** do not use the cloud model for this workload. There is no evidence it beats the local reconstruction. The smallest lift this study could detect was `PENDING`. The result is "not established".
- **Lift below the minimum:** do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for.
- **Backstop failed:** do not pilot. The lift may come with more false approvals than the margin allows.
- **Backstop not established at this size:** do not pilot on this evidence alone. The candidate made no false approvals here, but the study was too small to show the 2-point margin (bound reached: `PENDING`; templates needed: 183 with zero false approvals).
- **Cost or latency over ceiling:** do not adopt at today's price or speed. Measured cost `PENDING`, measured p95 latency `PENDING`, and what would have to change: `PENDING`.
- **All four conditions hold:** the synthetic evidence supports a supervised pilot of `PENDING candidate` (shadow mode, or under the customer's clinician review) on the customer's own de-identified cases, under a new pre-registration. This is not a recommendation for autonomous deployment. It rests on labels that did not pass a human audit.

## 2. What this memo can and cannot support

- **It can support:** a statement about which extractor made fewer weighted errors on these synthetic cases, under one fixed policy step, at a measured cost and speed; at best, a supervised pilot on the customer's own de-identified cases.
- **It cannot support:** autonomous deployment of any arm (unattended approvals, or any automated denial); a decision to send PHI outside the air gap, which is a legal and compliance decision; any claim that the local arm equals WardGate's worker or any production system; any claim about real cases.

## 3. What was compared

| Arm | What it is | Held-out status |
|---|---|---|
| Cloud candidate | `PENDING`, picked on dev by the [selection rule](preregistration.md#arms-and-frozen-configurations); selection trace in Stage B | `PENDING` |
| Local 8B | Polaris reconstruction of WardGate's constrained-decoding design (`qwen3:8b-q4_K_M`, JSON-schema decoding). WardGate's main branch has no worker package, so parity with WardGate's worker, or any production system, is not claimed. | `PENDING` |
| Regex / rules | Floor reference; secondary comparisons only | `PENDING` |
| Haiku 5.5 base | Adaptive thinking, `low` effort | `PENDING` |
| Sonnet 5.5 base | Adaptive thinking, `low` effort | `PENDING` |
| Opus 5.5 base | Adaptive thinking, `low` effort; full set only if it is the candidate, otherwise a capped subset | `PENDING` |

Every arm feeds the same span-grounding and payer-rule step, so the arms differ only in the extractor. No arm ran without thinking: Opus 5.5 cannot turn it off, so every Claude configuration uses adaptive thinking.

## 4. Decision rule results

| Condition | Rule | Result | Pass? |
|---|---|---|---|
| Lift | 95% interval for (local − candidate) weighted cost above zero, and point estimate at least D | estimate `PENDING`, interval `PENDING`, D `PENDING` | `PENDING` |
| False-approval backstop | U_FA = max(U_boot, U_tmpl) below 2 points | U_boot `PENDING`, U_tmpl `PENDING` (e = `PENDING` of K = `PENDING` templates) | `PENDING` |
| Cost | At most $50 per 1,000 cases, standard prices | `PENDING` | `PENDING` |
| Latency | p95 at most 60 s | `PENDING` | `PENDING` |

## 5. Primary result: weighted errors per 100 cases (held-out)

| Arm | Weighted errors per 100 cases | Paired difference vs local 8B | 95% interval | Templates / cases |
|---|---|---|---|---|
| Cloud candidate | `PENDING` | `PENDING` | `PENDING` | `PENDING` |
| Local 8B (reconstruction) | `PENDING` | — | — | `PENDING` |

## 6. Confusion matrices

One per scored arm, as counts and rates. Each repeated run contributes a third of a count.

| System decision \ correct answer | Meets criteria | Does not meet | Needs a human |
|---|---|---|---|
| Approve | `PENDING` | `PENDING` | `PENDING` |
| Deny | `PENDING` | `PENDING` | `PENDING` |
| Escalate | `PENDING` | `PENDING` | `PENDING` |
| Failed output | `PENDING` | `PENDING` | `PENDING` |

## 7. False approvals in detail

| Item | Value |
|---|---|
| Candidate false-approval rate (case level) | `PENDING` |
| Local 8B false-approval rate (case level) | `PENDING` |
| Templates where the candidate made any false approval (e / K) | `PENDING` |
| U_boot, U_tmpl, U_FA | `PENDING` |
| Case-level exact bound, cases treated as independent (secondary) | `PENDING` |
| Smallest margin this study could establish with zero false approvals | `PENDING` (1 − 0.025^(1/K_run)) |

## 8. Cost per 1,000 cases

| Line | Cloud candidate | Local 8B, already owned | Local 8B, dedicated machine | Label |
|---|---|---|---|---|
| API cost, standard prices | `PENDING` | — | — | measured |
| API cost, batch prices | `PENDING` | — | — | measured |
| Energy | — | `PENDING` | `PENDING` | power and time measured; price assumed |
| Hardware | — | 0 | `PENDING` | assumed |
| Operations | `PENDING` | `PENDING` | `PENDING` | assumed |
| Does the ordering flip when an assumed input is halved or doubled? | `PENDING` | | | |

## 9. Latency

| Arm | n | p50 | p95 | Largest time (upper bound on p95, confidence 1 − 0.95^n) |
|---|---|---|---|---|
| Cloud candidate | `PENDING` | `PENDING` | `PENDING` | `PENDING` |
| Local 8B (hardware: `PENDING`) | `PENDING` | `PENDING` | `PENDING` | `PENDING` |

Batch turnaround (operational, not latency): `PENDING`.

## 10. Failures

| Arm | Schema failures | Truncations | Refusals | Context overflows | Local timeouts | Unresolved after retries | Retries |
|---|---|---|---|---|---|---|---|
| `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` | `PENDING` |

## 11. Sample size: planned and achieved

| Item | Value |
|---|---|
| K_lift, K_FA (or "unattainable"), K_min | `PENDING`, `PENDING`, 30 (10 per pathway) |
| K_pool per pathway | `PENDING` (WardGate's generator has 8 per pathway; Polaris must add templates to reach at least 10) |
| K_target, K_afford, K_run per pathway | `PENDING` |
| Binding cap: pool, budget, or both | `PENDING` |
| Smallest detectable lift at K_run | `PENDING` |
| Opus subset: K_opus,req, K_opus, half-width achieved vs D | `PENDING` |
| Arms dropped for budget | `PENDING` |

## 12. Secondary results

Reported with Bonferroni-adjusted intervals (k = `PENDING`). "Better" or "worse" only where the adjusted interval excludes zero; otherwise "not distinguishable on this data". None of these can change the recommendation.

- Other pairs of scored arms: `PENDING`
- Haiku with `high` effort on the hardest criterion (`PENDING`) vs the Haiku base configuration at `low` effort: `PENDING`. This compares two effort levels; it is not a thinking-versus-no-thinking result.
- Weight sensitivity (20:5:1 and 5:5:1): does the decision flip? `PENDING`
- Per-criterion and per-pathway breakdowns: `PENDING`
- Caching and batching savings: `PENDING`

## 13. Label and data independence

| Item | Status |
|---|---|
| Independent human label audit (30 dev cases, kappa at least 0.80) | **Failed:** kappa 0.3375 on 30 dev cases of `wardgate-synthetic-v1` (2026-12-19). The auditor reported no domain knowledge, the packet was not stratified by label class as specified, and an AI summary of the policy was given after the first label, so the audit was not fully blind. Not repeated. |
| Gate G4 | **Waived, not passed** ([Amendment 1](preregistration.md#amendment-1-gate-g4-waived-not-passed), commit `d973f3b`). No result here is human-validated. |
| Model second read (not an audit) | A non-Claude, non-Qwen model labeled the 30-case round 03 dev packet from the written policy and agreed with the generated labels on 30 of 30. It shows only that another model reaches the same labels from the policy; it does not count toward G4. |
| WardGate's templates | Written by WardGate's autonomous build crew, which had a Claude captain. This could favor the Claude arms. |
| Polaris-added held-out templates | Author: `PENDING` (must be a person or a model family outside the arms) |
| Regex arm | `PENDING`. If ported from WardGate's grader package, it was written by the same crew with sight of WardGate's templates, which could favor the regex arm. |
| Label-support check | `PENDING` |
| Grader decoys (at least 50, 100% required) | `PENDING` |

## 14. Held-out touches, deviations and spend

| Item | Value |
|---|---|
| Held-out touches | None so far |
| Deviations from the pre-registration | Amendment 1: G4 waived after the audit failed (version 2, commit `d973f3b`). Others are recorded in the build log and listed here when the memo is generated. |
| Cumulative API spend | `PENDING` of the $10.00 hard ceiling |

## 15. When not to use the cloud model

- Whenever the air-gap requirement or PHI egress rules forbid sending clinical text outside the hospital network.
- For any autonomous approval or denial, whatever this memo's outcome.
- On real cases, before a confirmatory study on the customer's own de-identified cases.
- `PENDING`: any criterion or pathway where the local reconstruction or the regex arm did better.

## 16. What the customer would need next

- A decision from their compliance team on whether any cloud vendor is allowed, before any pilot is planned.
- De-identified historical cases with known outcomes, for a confirmatory study with its own pre-registration.
- If the backstop was not established: a held-out set large enough to show the false-approval margin (at least 183 templates with zero false approvals for a 2-point margin).
- `PENDING`: items from the failure analysis.

## 17. Reproducibility

| Item | Value |
|---|---|
| Harness commit | `PENDING` |
| Fixture hashes (dev, held-out, reserve if any) | `PENDING` |
| Model IDs, `anthropic-version`, thinking type and effort per configuration | `PENDING` |
| Local 8B pin (Ollama image, model digest, code commit) | `PENDING` |
| Price snapshot date | `PENDING` |
| Bootstrap seed and resamples | `PENDING`, 10,000 |
| Raw transcripts path | `PENDING` |
