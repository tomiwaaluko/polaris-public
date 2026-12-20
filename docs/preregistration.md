# Pre-registration (Stage A): is the cloud option worth it on synthetic WardGate cases?

> Decided by the agent overnight, not reviewed by Tomiwa.

**Status: Stage A frozen.** Tomiwa delegated the overnight design calls to the agents. The success criteria, decision rule and sizing rule in this file are frozen by the commit that adds this text. That commit must land before the first scored call. "Scored call" means any model call on labeled data, dev split included. The orchestrator confirms in the build log that no scored call happened before the freeze, and the freeze commit hash is copied into the [Stage B addendum](#stage-b-addendum). Tomiwa has not reviewed this file. If Tomiwa changes a Stage A rule after review, the change makes a new pre-registration id, which must be committed before any held-out run (see [Deviations](#deviations)).

**Predicted winner and why:** TODO (Tomiwa)

**What this models.** Polaris modeled a prior-authorization customer: WardGate's simulated hospital network (Suncoast Regional Health), which runs air-gapped. All data is synthetic. Nothing here describes a real client or real patients. The local arm is a Polaris reconstruction of the worker that WardGate's design describes, not WardGate's own code (see [Baseline](#baseline)).

**Structure source.** The section order follows the eval-genius pre-registration template ([alexgreensh/eval-genius](https://github.com/alexgreensh/eval-genius), `skills/eval-genius/templates/preregistration.md`, commit `103c7ab`, Apache-2.0, Copyright 2026 Alex Greenshpun). Polaris adds its own sections after the template's.

**What changed since the draft at `aa2c01a`**

- The criteria are frozen and labeled "decided by the agent overnight, not reviewed by Tomiwa" (the draft said "agent-proposed").
- A $10 cumulative hard spend ceiling, which overrides every earlier budget figure ([Spend](#spend-ceiling-and-stop-conditions)).
- The false-approval backstop now uses a bound that cannot collapse to zero when no false approvals are seen, and its sample size is capped at the real held-out pool.
- The Opus subset is capped at the templates actually scored, keeps the per-pathway minimum, and discloses unmet precision.
- The local arm is labeled a Polaris reconstruction of WardGate's constrained-decoding design. Parity with any WardGate worker is not claimed.
- Thinking: every Claude base configuration uses adaptive thinking at `low` effort. The F3 variant raises Haiku's effort on the hardest criterion. No arm runs without thinking, and no experiment compares thinking against none.
- The independent human label audit gates Stage B and the held-out run. Development runs may go ahead before it, on provisional labels.
- WardGate's generator has 8 held-out templates per pathway. Polaris must add templates before the first dev run to reach 10.
- No outcome authorizes autonomous deployment. The strongest outcome supports a supervised pilot.
- The latency sample is sized to the dev pool.

**Labels used in this file**

- `decided overnight`: a value the agent chose overnight under Tomiwa's delegation. Each has a one-line reason in the [thresholds register](#thresholds-register). Tomiwa has not reviewed any of them.
- `assumed`: an input with no measurement behind it. It must be replaced by a measurement, or by a figure with a stated source and date, before it is used.
- `observed`: read from a named file or commit.
- `Stage A`: everything in this file. Frozen before the first scored call.
- `Stage B`: a value that a Stage A rule computes from dev results (for example the sample size). It is filled in mechanically and committed in an addendum before any held-out run. Stage B cannot change a Stage A rule.

---

- **Id:** `prereg-2026-12-19-wardgate-cloud-option-v2` (Stage A, version 2; see [Amendment 1](#amendment-1-gate-g4-waived-not-passed). Version 1 was `prereg-2026-12-19-wardgate-cloud-option`)
- **Author / date:** drafted by the Cursor design agent (Claude Opus 5.5), 2026-12-19; revised and frozen overnight by the Cursor implementation agent (Claude Opus 5.5) on the orchestrator's delegation, 2026-12-19. Reviewer: TODO (Tomiwa)
- **Predicted winner and why:** TODO (Tomiwa)

## Amendment 1: gate G4 waived, not passed

**Decided by Tomiwa on 2026-12-19.** Drafted by Claude Code. This changes a Stage A rule, so it makes version 2 and must be committed before any held-out run. Where this section and the text below differ, this section governs. The original text is kept unchanged apart from the id and a pointer at G4.

**When it was made.** After the F2 and F3 development results existed, and after the human audit had failed. It is a post-hoc change to a gate. No held-out case had been rendered for scoring, viewed or run.

**The audit result stands.**

| Item | Value |
|---|---|
| Human audit, round 01 | **Failed.** Unweighted Cohen's kappa 0.3375 on 30 dev cases; threshold 0.80. |
| Packet SHA-256 | `7bc64d438182217f65ed95c63f45cebc2b15c7f2bf58071db21f6bb7f5e429ed` |
| Auditor | Reported no domain knowledge. The build log records that an AI summary of the policy was given to the auditor partway through (2026-12-19 15:24), after the first label and before the other 29 were submitted, so this audit was not fully blind. |
| Sampling | The packet was not stratified by pathway and label class as this file specifies. |
| Disagreements | An agent review of the 14 found no confirmed generator label error. It is not an independent check. |
| Rounds 02 and 03 | Packets were exported. No person labeled either. |

**What changes**

- Gate G4 is **waived**. It is not passed, and no human check replaces it. The audit is not repeated.
- Stage B may be frozen, the confirmatory held-out fixture rendered and held-out inference run without G4. This replaces the G4 rules in the gate table, in [Splits and held-out access](#splits-and-held-out-access) and in [Independent human label audit](#independent-human-label-audit), including "A missing audit is never reported as passed, waived, or replaced by an agent check".
- The held-out fixture is rendered with the committed `generator.py` and `templates.py` that produced the v1 dev fixture. The v1 dev split stays the split of record. `wardgate-synthetic-v2-dev` was used only for the round 03 packet, so no development run is repeated.
- G5 and every threshold, weight, sizing rule, spend ceiling and stop condition are unchanged.

**What may be claimed**

- Every Stage B, F4 and memo result carries the label **"G4 waived: labels not human-validated (human audit failed, kappa 0.3375)"**.
- No result is described as human-validated, audited or as passing G4. Code and summaries record the audit as failed and the gate as waived, never as passed.
- Any pilot recommendation says that it rests on labels that did not pass a human audit.

**Model second read (supplementary, not an audit).** After the decision to waive, `gpt-6.3-astra` (a family outside the arms) labeled the round 03 packet once, from `policy_spec.md` and each case's id, pathway and note. It did not see the generated labels, and its run made no tool calls. It agreed on 30 of 30 cases (kappa 1.0). This shows only that another model, reading the written policy, reaches the generated labels on these templated notes. It does not show that the policy is right, that the notes are realistic or that a person would agree. It does not count toward G4. Files (Git-ignored), in `customers/wardgate/data/audit/round-03/`: `model_second_read_labels.jsonl` (SHA-256 `b34c0c5b8f13d9a0fde3de4e24ce70699ed113c9534d09680f097ae250f16063`) and `model_second_read_result.json`.

## Promise

> On synthetic WardGate-style prior-authorization cases, does a cloud Claude configuration make enough fewer costly mistakes than Polaris's reconstruction of WardGate's constrained local 8B worker, at an acceptable price and speed, to justify a supervised pilot on the customer's own de-identified cases?

"Better" means fewer weighted errors per 100 cases, where approving a request that does not meet the payer's criteria counts most.

## What a result can and cannot support

This study produces offline evidence on synthetic cases. It is not a deployment decision.

- **It can support:** a statement about which extractor made fewer weighted errors on these synthetic cases, under one fixed policy step, at a measured cost and speed. In the best outcome, it supports a supervised pilot: the candidate runs in shadow mode, or with every packet still going through the customer's clinician review, on the customer's own de-identified cases, under a new pre-registration.
- **It cannot support:** autonomous deployment of any arm (unattended approvals, or any automated denial, which the customer forbids); a decision to send PHI outside the air gap, which is a legal and compliance decision this study does not address; any claim that the local arm equals WardGate's worker or any customer's production system; any claim about real cases.

Every memo states both lists, whatever the outcome.

## Gate sequence

The order is fixed. Each gate is logged in the build log with its evidence when it passes.

| # | Gate | Must pass before | Allowed before it passes |
|---|---|---|---|
| G0 | Stage A frozen (this file committed) | Any scored call | Code, fixtures and tests that make no model call on labeled data |
| G1 | Held-out pool has at least 10 templates per pathway; generator, template registry, split assignment and seed hashed and committed (in the private development repository; the seed and assignment record are withheld from this release) | The first dev run | Writing and checking templates |
| G2 | Grader passes 100% of decoys; import-boundary test passes; label-support check passes | The first dev run | Unscored smoke calls on unlabeled synthetic prompts, counted against the spend ceiling |
| G3 | Development runs (F2, F3) on provisional labels | — | Every result is labeled "provisional labels: human audit pending" |
| G4 | Independent human label audit passes ([details](#independent-human-label-audit)). **Waived, not passed: [Amendment 1](#amendment-1-gate-g4-waived-not-passed)** | Stage B freeze; rendering the confirmatory held-out fixture; any held-out inference | F2 and F3 on provisional labels |
| G5 | Stage B addendum committed | Any held-out inference | — |
| G6 | Confirmatory held-out pass (F4) | The memo's recommendation | — |

If G1 is not met when the first dev run starts, the held-out pool stays as it is, no confirmatory run is possible, and every result is development-only. If G4 is not met, F4 does not run.

## Variables

| Kind | Name | Values / definition |
|---|---|---|
| Lever | Extractor configuration | Exactly one per comparison. Primary: the cloud candidate (picked on dev, see [Arms](#arms-and-frozen-configurations)) against the local 8B reconstruction. The policy step after extraction is the same for every arm. |
| Outcome (primary) | Weighted error cost per 100 cases | Mean over cases of the error weight in the [cost matrix](#error-weights), times 100. Lower is better. Unit: weighted-error points per 100 cases. |
| Outcome (secondary) | Error profile and quality | Confusion-matrix cells; false-approval, false-denial and escalation rates; decision accuracy; failure rate by type; per-criterion field accuracy; span-grounding rate; per-pathway results; run-to-run disagreement. |
| Outcome (cost/latency) | Spend and speed | Tokens per case from each response's `usage` object (input, output, cache write, cache read); cloud cost per 1,000 cases at standard and batch prices; local cost per 1,000 cases ([method](#cost)); p50/p95 latency from the [synchronous sample](#latency); batch turnaround. |
| Controls | Pinned per run | Fixture version and SHA-256 hash per split; model ID; one `anthropic-version` header value for every run; system prompt hash; JSON schema hash; `max_tokens`; `thinking` type and `output_config.effort` per configuration; Ollama version, model tag and digest, quantization, context size, seed and temperature; harness commit; repeats per configuration; price-list snapshot date; client host and network location. |

## Placement and weight

- **Where:** a decision point (a modeled customer's buy decision) and a public claim (the write-up).
- **Instrument:** eval.
- **Tier:** release. One confirmatory pass on the held-out set per frozen configuration.

## Baseline

- **Primary baseline: the local 8B arm, a Polaris reconstruction (observed facts below).** WardGate's main branch (private repository, read 2026-12-19) has no `worker/` package. Its README describes worker modules, but the tree at that read lists only a worker probe script under worker-related paths. WardGate's M3 worker code exists only on an unmerged draft pull request in its private repository. WardGate recorded an M3 stop under its Section J.6 condition 2 on 2026-12-11 (its recorded stop note at that read).
- **How Polaris builds it.** Polaris builds its own local arm from the settings in WardGate's constrained-decoding design (private design note, read 2026-12-19): Ollama serving `qwen3:8b-q4_K_M`, decoding with `format=<json_schema>`, `temperature=0`, `num_ctx=6144` (falling back to `4096`), `OLLAMA_NUM_PARALLEL=1`, and a fixed seed, with WardGate's 120-second per-case limit. The same Polaris span-grounding and policy step that every arm uses comes after it (see [Arms](#arms-and-frozen-configurations)). The image tag, model digest and code commit are pinned in Stage B. If any code is taken from an unmerged draft pull request, its commit is recorded, and the arm is still called a reconstruction.
- **What this means for claims.** Parity with an existing WardGate worker cannot be asserted, because WardGate's main branch has none, and parity with the draft is not tested. Everywhere, the memo calls this arm "the local 8B (Polaris reconstruction of WardGate's constrained-decoding design)". It scopes the recommendation to this synthetic comparison, and it never presents the result as a comparison with a customer's production system.
- **Context from WardGate's own records (observed; not Polaris data; used for no threshold).** On WardGate's 40-case dev split, its records describe a draft 8B extraction that did not beat its regex baseline over two prompt iterations, and a downstream policy with zero invalid approvals (recorded in its private repository, read 2026-12-19). So zero false approvals in both primary arms is the expected case. That is why the [backstop](#decision-rule) is built to stay valid at zero events.
- **Floor reference:** a regex / rules arm. It is Polaris-owned code that lives outside `grader/`. It may be ported from WardGate's regex baseline in its private repository, with the port recorded. Its comparisons are secondary.
- **Existing Polaris runs:** none. Both baselines run first on dev (milestone F2).
- **Fixture version and hash:** Stage B.

## Arms and frozen configurations

- **One fixed policy step for every arm.** Every arm (Claude, local 8B, regex) extracts criteria with verbatim evidence spans. The same Polaris span verifier and payer-rule step turns each extraction into the scored routing state. Any routing suggestion in a raw output is captured only for diagnostics. So the arms differ only in the extractor, which is the single lever under test. This follows WardGate's span-grounding design, which rejects letting the model emit approvals or denials.
- **Claude base configurations (F2).** There is one per model: Haiku 5.5, Sonnet 5.5 and Opus 5.5. All three use the same prompt, schema and `max_tokens`, and the same thinking setting: `thinking: {"type": "adaptive"}` with `output_config.effort: "low"`.
  - **Why this setting.** It is the only setting that is both valid and identical on all three models. Opus 5.5 cannot turn thinking off: `"disabled"`, `"between_tools"` and `"enabled"` with `budget_tokens` each return a 400 error. Sonnet 5.5 can turn off only up-front thinking (`"between_tools"`, at `high` effort or below). Haiku 5.5 accepts `"disabled"` at `high` effort or below. Effort is set explicitly because the API defaults differ: `medium` on Opus 5.5, `high` on Sonnet 5.5, `medium` on Haiku 5.5. Checked on 2026-12-19 against Anthropic's [thinking](https://platform.claude.com/docs/en/build-with-claude/thinking) and [effort](https://platform.claude.com/docs/en/build-with-claude/effort) pages.
  - **What it does not control.** Adaptive thinking lets each model decide whether and how much to think, so the same setting does not mean the same amount of thinking. Thinking counts toward `max_tokens`, and it shows up in each arm's measured output, cost and latency.
  - **Rejected alternatives.** A no-thinking baseline is impossible on Opus 5.5. Model-specific minimum settings (Opus adaptive at `low`, Sonnet `"between_tools"`, Haiku `"disabled"`) were rejected because three different mechanisms would be confounded with the model. The docs also warn that Haiku 5.5 with thinking disabled can skip a needed tool call when JSON output is requested.
  - The base configurations keep this thinking setting through every tuning iteration.
- **F3 variants (at most 3 more Claude configurations).**
  - **Higher effort on the hardest criterion, Haiku 5.5 only.** This is the Haiku base configuration plus one extra Haiku call that handles the [hardest criterion](#tuning-budgets-and-choices-fixed-in-advance) alone, with adaptive thinking at `output_config.effort: "high"`. That call's answer for that criterion replaces the base call's answer. Cost and latency include both calls.
  - Optionally, a routed configuration: a cheaper model first, escalating to a stronger one on abstain or low confidence, with the threshold set on dev. Optionally, one other variant, named in the build log before it runs.
  - Prompt caching and batching do not change outputs, so they are measured as cost, not entered as candidates.
- **No experiment in this study compares thinking against no thinking.** The F3 effort variant compares Haiku at `high` effort with Haiku at `low` effort on one criterion. The memo describes it that way.
- **Cloud configurations considered on dev:** at most 6 frozen Claude configurations, which include the three base configurations.
- **Candidate selection on dev.** The steps are mechanical; the result goes in Stage B.
  1. Keep the configurations whose dev cost per 1,000 cases at standard prices is at most the cost ceiling and whose dev p95 latency is at most the latency ceiling.
  2. Among those, find the one with the lowest dev weighted error cost.
  3. Any kept configuration whose paired dev interval against that one includes zero counts as tied with it. Pick the cheapest of the tied group.
  4. If no configuration passes step 1, pick the lowest dev weighted error cost among all of them, so the lift question still gets answered. The memo then reports the cost or latency miss.
- **Arms scored on held-out (at most 6):** the candidate, the three base configurations, the local 8B and the regex arm. If the candidate is a base configuration, there are 5. The [spend rules](#spend-ceiling-and-stop-conditions) may drop secondary Claude arms. A dropped arm is reported from dev only, labeled "not scored on held-out: budget".
- This file does not say which configuration is expected to win. That prediction is Tomiwa's: TODO (Tomiwa).

## Splits and held-out access

- **The pool that exists today (observed).** WardGate's generator (private repository, read 2026-12-19; its template registry) has disjoint note-template pools for dev and held-out. Each split has 2 templates for each of 4 label classes (`AUTO_STAGE`, `CLINICIAN_REVIEW`, `ABSTAIN_ESCALATE`, `REJECTED`) in each of 3 pathways (lumbar MRI, knee arthroplasty, CT angiography). That is 8 templates per pathway and 24 per split. WardGate renders 40 dev cases and 80 held-out cases from them with seed 42 (WardGate's generator/grader design). WardGate's records say its held-out split has never been run.
- **Dev and held-out stay separate.** Polaris uses its own synthetic template registry inspired by WardGate's three pathways. It assigns that registry to disjoint dev, held-out and reserve pools before any inference. Nothing (budget, time, a failed gate) permits tuning on held-out or merging the splits.
- **Per-pathway minimum.** Held-out needs at least 10 templates per pathway, with every scoring class represented across cases in at least two templates per pathway. The registry and assignment must meet this design before the first dev run (gate G1).
  - Templates are disjoint from the phrasing in the other splits. Each is written by a person or by an author outside every arm's model family (not Claude, not Qwen), and its author is recorded in the fixture manifest.
  - WardGate's repository is not edited. Polaris cites WardGate's design as read on 2026-12-19 and keeps its own fixture generator in its own tree.
  - No template is added after any dev result has been seen.
- **Dev** needs at least 4 templates per pathway (WardGate has 8). Dev is used for all tuning, candidate selection, sizing and the latency sample.
- **Cases per template.** Within a pass, every template contributes the same number of cases and every case has the same repeat count for a given arm. Match the case count per template between dev and held-out, and record it in Stage B.
- **Held-out is scored once per frozen configuration.** One pass is 3 repeated runs (1 for the deterministic regex). The list of configurations is fixed in Stage B.
- **The confirmatory held-out fixture is rendered with the generator version that passed the human audit (G4).** Any earlier deterministic hash-only materialization is an artifact check. Treat it as sealed, and render the actual scored inputs only after G4. No one views them or runs any model on them before G5.
- Held-out case text is not committed in plain text before the confirmatory run, only its hash. It is published after the run.
- **What counts as touching the held-out set:** scoring an extra configuration; re-running a pass for any reason other than the [infrastructure rules](#failure-accounting); changing a prompt, the grader, a label or a threshold after seeing any held-out number.
- **If it is touched:** log it in the build log at once, list it in the memo's caveats, and treat the touched results as exploratory. A confirmatory claim then needs one pass of the newly frozen configurations on a reserve pool, under the same once-only rule. That pool counts only if it was built, hashed and sealed before the first dev run. If there is no reserve, or the reserve is also touched, no confirmatory claim is possible, and the memo says so.

## Success criteria and decision rule

> Decided by the agent overnight, not reviewed by Tomiwa.

These criteria are frozen with Stage A.

**Primary comparison (exactly one):** the cloud candidate against the local 8B (Polaris reconstruction), on the held-out pass.

**Primary metric (exactly one):** weighted error cost per 100 cases.

### Error weights

Each case gets one system decision and one correct answer. The mapping is decided here; the adapter implements it and does not change it.

- **System routing state to decision:** `AUTO_STAGE` means Approve. `CLINICIAN_REVIEW` maps to the clinician-review bucket (`DENY` in the score wire format). `ABSTAIN_ESCALATE` maps to Escalate. The clinician-review bucket includes cancelled and urgent incomplete cases. It does not denote an authorization denial. Any fail-closed or degraded state (for example a timeout, a schema failure or `DEGRADED_NEEDS_REVIEW`) is a Failed output.
- **Gold label to correct answer:** apply the same bucket mapping to the policy result from the sealed facts. The evaluator only produces synthetic scores. No authorization action occurs.

| System decision | Correct: meets criteria | Correct: clinician review | Correct: abstain and escalate |
|---|---|---|---|
| Approve (packet staged as meeting criteria) | 0 | 10, false approval | 10, false approval |
| Clinician review (score key: Deny) | 5, false denial | 0 | 5, false denial |
| Escalate (abstain, human review) | 1, needless escalation | 1, needless escalation | 0 |
| Failed output (no valid decision) | 5 | 5 | 5 |

All weights are `decided overnight` (reasons in the [register](#thresholds-register)). The historic false-denial metric name means an erroneous clinician-review disposition in this experiment. Every arm reports the full matrix as counts and rates, with each repeated run contributing a third of a count. If a configuration uses a confidence threshold (for example, routing to a stronger model on low confidence), the threshold is chosen on dev to minimize weighted cost under these weights. It is never chosen on held-out.

### Decision rule

The memo recommends a supervised pilot of the cloud candidate only if **all four** conditions hold on the held-out pass:

1. **Lift (superiority).** The 95% paired, stratified cluster-bootstrap interval for (local 8B weighted cost minus candidate weighted cost) lies entirely above zero, **and** the point estimate is at least the minimum lift D. D is 25% of the local 8B's dev weighted cost, and its absolute value is fixed in Stage B. If the local 8B's dev weighted cost is 0, no lift is possible, and the outcome is "no room for lift".
2. **False-approval backstop (non-inferiority, margin 2 percentage points).** The condition passes only if U_FA < 0.02, where U_FA is the larger of two upper bounds:
   - **U_boot:** the upper end of the 95% stratified cluster-bootstrap interval for (candidate false-approval rate minus local 8B false-approval rate), from the same resamples as the lift.
   - **U_tmpl:** a one-sided 97.5% upper bound for the mean probability of any candidate false approval within a template. Let K be the number of scored templates, and q = e/K where e is the number with at least one candidate false approval in any repeat. For 0 < q < 1, solve K ? KL(q || U_tmpl) = log(40) on (q, 1), where KL(x || p) = x log(x/p) + (1 ? x) log((1 ? x)/(1 ? p)). If e = 0, use 1 ? 0.025^(1/K). If e = K, use 1.
3. **Cost (ceiling).** The candidate's cost per 1,000 cases at standard API prices, from held-out usage fields, is at most $50.
4. **Latency (ceiling).** The candidate's p95 latency per case from the synchronous sample is at most 60 seconds.

**Why the backstop is built this way**

- **The bootstrap alone degenerates.** With zero false approvals in both arms, every resample gives a difference of 0. The interval is then [0, 0], and the condition would pass at any sample size, even 10 cases.
- **U_tmpl is valid at zero events.** A template's false-approval rate (over its cases and runs) is at most 1 if the template has any false approval, and 0 otherwise. So the share of templates with any false approval bounds the candidate's rate from above. The candidate's rate in turn bounds the difference from above, because the local rate cannot be negative. U_tmpl is therefore an upper bound on the difference that does not depend on the bootstrap and cannot collapse to zero. With independent templates, even when event probabilities differ across pathways, the product moment-generating function is bounded by that of a binomial with the same mean probability (concavity of log). Inverting its Chernoff lower-tail bound gives U_tmpl. Equal cases per template ensure the same weighting for the candidate rate.
- **What it costs.** U_tmpl ignores the local arm's false approvals and treats one false approval as if it touched the whole template, so it is conservative. With zero candidate false approvals, U_tmpl drops below 2 points only at 183 or more templates (1 − 0.025^(1/183) = 0.019956). At smaller sizes it is: 14.2 points at 24 templates, 11.6 at 30, 9.7 at 36, 6.0 at 60.
- **The planned bound cannot pass at WardGate's pool size.** Even if every case were independent, 80 held-out cases with zero false approvals give an upper bound of 4.5 points. So at WardGate's pool size, this specified bound cannot show a 2-point margin. This is known before any run and stated here so that it is not discovered later. At the sizes the $10 ceiling is likely to allow, the confirmatory study can establish or reject the lift, but it cannot by itself support a pilot. The memo reports the bound it achieved and the size that would be needed.

**Notes on the rule**

- **No correction across the four conditions is needed.** A recommendation needs every condition to pass, so the chance of wrongly recommending is no higher than the chance of wrongly passing any single condition (an intersection-union test). Each condition is checked at its stated level.
- **At a true lift exactly equal to D, condition 1 passes about half the time.** That is intended: D is defined as the line where adopting stops being worth it. Larger true lifts pass more often. The sizing step targets 80% power for the interval to clear zero at D.
- **Cost uses standard prices** because the latency ceiling describes synchronous use. Batch cost is reported next to it, for a customer who can wait up to 24 hours.

| Comparison | Type | Role |
|---|---|---|
| Candidate vs local 8B, weighted cost | Superiority with a minimum lift | Primary |
| Candidate vs local 8B, false-approval rate | Non-inferiority, 2-point margin, bound U_FA | Decision condition |
| Candidate cost per 1,000 cases | Ceiling | Decision condition |
| Candidate p95 latency | Ceiling | Decision condition |
| Every other pair of scored arms, weighted cost | Two-sided | Secondary |
| Haiku with `high` effort on the hardest criterion vs the Haiku base configuration (`low` effort) | Two-sided | Secondary |
| Prompt caching and batching | Cost difference | Secondary, descriptive |

### What the memo says in each outcome

The memo checks the rows in this order and uses the first row that applies as its recommendation. If more than one decision condition fails, it lists every failing condition.

| Outcome | Memo recommendation |
|---|---|
| NOT RUN: the confirmatory pass did not happen. Reasons: the human label audit was not done or did not pass; the held-out pool is below 10 templates per pathway; or the spend ceiling cannot cover the candidate on 10 templates per pathway | No recommendation. Development results are reported as development-only, with the reason the confirmatory pass did not run. |
| CANNOT-MEASURE: the grader failed a decoy; infrastructure failures stayed above the limit; the held-out set was touched with no usable reserve; or a pass was stopped by the spend ceiling | No recommendation. The memo says what broke and what would be rerun. |
| No room for lift: the local 8B made no weighted errors on dev | Do not use the cloud model for this workload. The local reconstruction made no weighted errors on dev. |
| The lift interval lies entirely below zero | Do not use the cloud model for this workload. The local reconstruction did better on this data. |
| The lift interval includes zero | Do not use the cloud model for this workload. There is no evidence it beats the local reconstruction. The memo states the smallest lift this study could detect, and calls the result "not established", never "no difference". |
| The lift interval is above zero, but the point estimate is below D | Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for. |
| Lift holds; U_FA ≥ 0.02 and either e > 0 or U_boot ≥ 0.02 | Do not pilot. The lift may come with more false approvals than the margin allows. |
| Lift holds; backstop not established at this size (e = 0 and U_boot < 0.02, but U_tmpl ≥ 0.02) | Do not pilot on this evidence alone. The candidate made no false approvals here, but the study is too small to show the 2-point margin. The memo states U_tmpl and the number of templates needed (183 with zero false approvals). |
| Lift holds, but cost or latency is over its ceiling | Do not adopt at today's price or speed. The memo states the measured cost and latency and what would have to change for the answer to flip. |
| All four hold | The synthetic evidence supports a supervised pilot of the candidate (shadow mode, or under the customer's clinician review) on the customer's own de-identified cases, under a new pre-registration. This is not a recommendation for autonomous deployment. |

Whatever the outcome, every memo also says:

- both lists from [What a result can and cannot support](#what-a-result-can-and-cannot-support);
- that the cloud model must not be used whenever the air-gap requirement or PHI egress rules forbid it;
- that the local arm is a Polaris reconstruction, so the result says nothing about WardGate's own worker or any production system;
- that a result on synthetic data must be confirmed on the customer's own de-identified cases before any production decision.

## Secondary and exploratory analyses

**Secondary (pre-listed).** These are reported in a separate "Secondary results" section of the memo, each with a point estimate and an interval:

- The secondary family: every pairwise comparison on the primary metric among the scored arms, except the primary comparison (up to 14 pairs with 6 arms), plus the Haiku effort variant against the Haiku base configuration. Stage B fixes the exact count k.
- Descriptive readouts: confusion-matrix cells, error rates by type, decision accuracy, failure rates by type, per-criterion and per-pathway breakdowns, span-grounding rate, run-to-run disagreement, cost lines, latency, batch turnaround, caching savings. The false-approval readout also shows the case-level exact bound (cases treated as independent) next to U_tmpl, so a reader can see how much the template unit costs.
- A weight sensitivity check: the primary result recomputed with weights 20:5:1 and 5:5:1 (false approval : false denial : escalation, failed output equal to the false-denial weight). If the decision would flip under either, the memo says so plainly.

How secondary results may be reported:

- Words like "better" or "worse" are allowed only when the Bonferroni-adjusted interval (confidence level 1 − 0.05/k) excludes zero. Otherwise the memo says "not distinguishable on this data".
- Per-criterion and per-pathway breakdowns explain where errors come from. They support no claims of their own. If Claude does worse than a baseline on some criterion, the memo still says so.
- Secondary results may not change the recommendation, may not appear in the memo's summary as findings, and may not be promoted to primary after the fact.

**Exploratory.** Anything not listed here or in Stage B, including anything noticed after seeing results, and any result from a touched held-out set. It is labeled "exploratory", carries no significance language, and never appears in the summary, a resume bullet or the public post as a result. It may be written up as a question for a future study.

## Falsifier

> If the upper end of the 95% lift interval is below the minimum lift, the cloud candidate cannot deliver the smallest worthwhile improvement on this data. If the whole interval is below zero, the local reconstruction is better. In either case the memo recommends not using the cloud model for this workload, and the write-up reports it as a negative result.

## Outlier rule

> No case or template is dropped. The memo reports each template's contribution to the primary difference and names any template that contributes more than 25% of it. Labels found to be wrong after the run are not corrected in the primary analysis. Confirmed label errors (checked against the written payer policy) are listed, and a secondary re-analysis without them is reported next to the primary one.

## Noise floor and repeated runs

- **No seed exists on the Claude side.** The Messages API request body has no `seed` parameter. From API version `2026-10-21`, `temperature`, `top_p` and `top_k` are removed, and sending any of them returns a 400 error on every model. Anthropic's glossary says that even at temperature 0 "the results will not be fully deterministic". Checked on 2026-12-19 against the [Create a Message reference](https://platform.claude.com/docs/en/api/messages/create), the [API versions page](https://platform.claude.com/docs/en/api/versioning) and the [glossary](https://platform.claude.com/docs/en/about-claude/glossary).
- **Adaptive thinking adds variation.** Each model decides per request whether and how much to think, which is one more reason to repeat runs.
- **Repeated runs replace seeds.** Each Claude configuration and the local 8B run 3 times per split. The regex arm runs once, because it is deterministic.
- **Local 8B:** WardGate's constrained-decoding design specifies temperature 0, and Polaris also fixes a seed. It still runs 3 times, and the report says whether the repeats agree. (Whether GPU inference is bit-for-bit repeatable on this setup has not been verified.)
- **Per-case score** is the mean over that case's runs. The bootstrap then resamples templates. Three runs of N cases are N cases for the statistics, not 3N independent samples.
- **Noise floor,** reported per arm from dev: the share of cases whose repeats disagree, and the run-to-run spread of the primary metric.
- **Minimum detectable effect:** see [Sample size](#sample-size-caps-and-disclosure).

## Clustering

- **Generating unit:** the note template a case was rendered from. In WardGate's generator that is one entry of `its dev template pool` or `its held-out template pool` (pathway, label class, index). Polaris-added templates get their own ids. Cases from one template share wording and evidence layout, so their errors are correlated. In WardGate's generator the label class is constant within a template.
- **Stratum:** the clinical pathway (three in WardGate: lumbar MRI, knee arthroplasty, CT angiography).
- **How each case's cluster is identified:** the Polaris fixture layer writes `generating_unit_id` and `stratum` into each case's manifest record when the case is created, from the template registry. Clusters are never inferred afterwards. The runner never sees these fields.
- **Nesting:** each synthetic patient is used in one template only. Payer policy text is shared within a pathway, which is why the pathway is the stratum.
- **Analysis:** a stratified cluster bootstrap. Templates are resampled with replacement within each pathway, keeping the number of templates per pathway. The statistic is the mean paired difference over all cases in the resample. 10,000 resamples, a percentile 95% interval, and a recorded seed.
- **Minimum:** at least 10 templates per pathway on held-out, and at least 4 per pathway on dev, so that dev intervals (used in candidate selection) can be computed at all.
- **Reported:** templates and cases per pathway, the estimated intra-template correlation of the paired difference, the design effect, and the effective number of cases.

## Sample size, caps and disclosure

Sizing happens after F3, after the human audit passes (G4), and before Stage B. It uses only dev results and the price snapshot, so it makes no paid API call.

**Lift sizing, K_lift**

1. From the dev passes of the candidate and the local 8B, compute each dev template's mean paired difference in weighted cost: d_1 … d_k, for k dev templates. Take their standard deviation s and its one-sided 80% upper confidence limit, s_up = s × sqrt((k − 1) / χ²(0.20; k − 1)). Here χ²(0.20; k − 1) is the 20th percentile of the chi-square distribution with k − 1 degrees of freedom.
2. **Formula:** templates needed, K = ceil( (z_0.975 + z_0.80)² × s_up² / D² ) = ceil( 7.85 × s_up² / D² ). If s = 0, K = 0, and the per-pathway minimum decides.
3. **Simulation check:** draw K templates with replacement from the dev templates' per-case paired differences, shift them so that the true mean difference equals D, and run the exact analysis above. Repeat 1,000 times. Power is the share of runs whose interval lower end is above zero. Search upward from the formula's K to the smallest K with at least 80% power. If formula and simulation disagree, use the larger K. Call the result K_lift.

**Backstop sizing, K_FA**

- Let π̂ be the share of dev templates where the candidate made at least one false approval in any run.
- If π̂ = 0: K_FA = 183, the smallest K with 1 − 0.025^(1/K) < 0.02.
- If 0 < π̂ < 0.02: K_FA is the smallest K of at least 183 for which, with e drawn from Binomial(K, π̂), U_tmpl < 0.02 with probability at least 0.80. This is an exact binomial sum, with no simulation.
- If π̂ ≥ 0.02: K_FA is unattainable. No held-out size can be expected to pass the backstop, given the dev estimate. With 24 dev templates, a single dev template with a false approval gives π̂ = 1/24 = 0.042, so this applies whenever the candidate makes any false approval on dev.

**Caps**

- **K_min** = 10 templates per pathway (30 in total).
- **K_pool** = the number of held-out templates in the sealed pool. K_pool,p is the count in pathway p.
- **K_target** = max(K_lift, K_FA, K_min) if K_FA ≤ K_pool. Otherwise K_target = max(K_lift, K_min), because templates beyond the lift's need cannot make the backstop pass within the pool.
- **K_afford** = the largest K whose projected held-out spend fits under the ceiling, after the reductions in the [spend rules](#spend-ceiling-and-stop-conditions).
- **K_run = min(K_target, K_pool, K_afford).** If K_run cannot keep 10 templates in every pathway, the confirmatory pass does not run (outcome NOT RUN).
- **Allocation:** K_run is split across pathways in proportion to K_pool,p, rounded so that every pathway keeps at least 10. Within each pathway, use a seeded random draw conditional on at least two scored templates representing each scoring class. Enforce coverage against a sealed registry of template scenario classes validated at G1, without reading held-out notes or individual labels. If no subset has the needed coverage at that allocation, increase the affected pathway's allocation within the pool and budget. If that is infeasible, record NOT RUN before any held-out inference. Record the seed and coverage check in Stage B. Unused held-out templates remain sealed.

**Disclosure.** Whenever K_run < K_target, or K_FA is unattainable, Stage B and the memo state:

- the smallest lift the study can detect at K_run: 2.80 × s_up / sqrt(K_run);
- the smallest false-approval margin it could establish with zero false approvals: 1 − 0.025^(1/K_run);
- which cap was binding: the pool, the budget, or both.

The memo then says the study could only detect lifts of at least that size, and it reports a null result as "not established".

**Opus rule: the smallest Opus sample that answers the question, capped at what is scored**

- If the Opus base configuration is the dev-picked candidate, it runs on all K_run templates, because the primary comparison needs it. Any routed candidate that falls back to Opus also runs on all K_run templates.
- Otherwise Opus is secondary, and the only question for it is where it lands relative to the decision line. Its required size is K_opus,req = max(K_min, ceil((1.96 × s_opus,up / D)²)), where s_opus,up is the upper limit (computed as in step 1) of the spread of the template-level paired differences between Opus and the local 8B on dev.
- **Size used:** start with K_opus = min(K_opus,req, K_run). Apply the same per-pathway minimum and class coverage constraint within K_run to preserve pairing. If coverage requires more Opus templates than initially projected, increase K_opus within K_run and the remaining budget. If that is infeasible, report Opus from dev only.
- **Unmet precision:** if K_opus < K_opus,req, Stage B and the memo state the planning half-width achieved, 1.96 × s_opus,up / sqrt(K_opus), next to D. They also say that Opus's position relative to the decision line is not pinned down to within D.
- The spend rules may drop Opus from held-out entirely. Opus is then reported from dev only, labeled "not scored on held-out: budget".

**Illustration only: assumed inputs, not a plan.** A local calculation with made-up but plausible inputs shows the scale involved. It uses binary decision accuracy instead of the weighted metric, for simplicity, and ignores run-to-run noise. Assumed: 20% of cases where exactly one arm is correct, 5 cases per template, intra-template correlation of 0.1 or 0.3, 5% significance, 80% power.

| True accuracy difference | Templates needed (correlation 0.1) | Templates needed (correlation 0.3) |
|---|---|---|
| 5 points | 174 | 273 |
| 10 points | 42 | 66 |
| 15 points | 18 | 28 |

On these assumptions, 16 templates of 5 cases could only reliably detect differences of about 15.5 points (correlation 0.1) to 18.8 points (correlation 0.3). A cluster-bootstrap simulation agreed with the formula: 42 templates gave 0.787 simulated power, and 16 templates gave 0.453, for a 10-point difference. WardGate's real held-out pool is 24 templates today, and Polaris must raise it to at least 30. Stage B replaces all of this with dev measurements.

## Labels and independence

- **Where labels come from:** the generator's oracle record, written from the facts the generator planted. The sealed grader's own implementation of the written payer policy checks each record, and any disagreement is fixed in the generator before the first dev run. Labels never come from reading the rendered text with the runner's rules or the regex arm's rules.
- **Label-support check:** at generation time, every fact a label depends on must appear verbatim in the rendered, redacted text. A case that fails is fixed in the generator before any dev run.

### Independent human label audit

- **Who:** a person who did not write any template, chosen by Tomiwa: TODO (Tomiwa). An agent cannot do this audit, and an agent's labels never count as it.
- **What:** 30 dev cases, stratified by pathway and label class, labeled from the rendered text alone, without seeing the generated label. Unweighted Cohen's kappa against the generated labels, over the three Polaris routing classes, must be at least 0.80.
- **When:** at any time after Stage A and the grader decoy gate (G2). It is required before Stage B is frozen, before the confirmatory held-out fixture is rendered, and before any held-out inference (gate G4). F2 and F3 may run before it, on provisional labels. Every result from them carries the label "provisional labels: human audit pending".
- **If it is not done:** there is no Stage B and no F4, and every result stays development-only. Every report says "human label audit: not done". A missing audit is never reported as passed, waived, or replaced by an agent check.
- **If kappa is below 0.80:** fix the labeling guideline or the generator, release a new dev fixture version, and repeat the audit on it with the same procedure. Then, before F4:
  - dev results for cases whose labels changed but whose text did not are re-graded from stored outputs, with no paid call;
  - cases whose text changed are re-run for every configuration (paid, counted against the ceiling, not a new tuning iteration);
  - each arm's best iteration, the candidate selection, the hardest criterion, D and the sizing are all recomputed;
  - results from the old fixture version stay in the log, marked superseded.
- **Generator changes after any dev run** are allowed only to fix label errors found by the audit or the label-support check, never in response to model outputs. Each change is logged with its audit evidence. Confirmed label errors found in an audit that passes are fixed the same way, before Stage B.
- Held-out cases are not hand-read before the confirmatory run.

### Keeping the data independent of the arms

- No model under test generates, paraphrases or labels any case. That excludes every Claude model and anything from the local 8B's model family (Qwen). Any LLM paraphrase step must use a model family outside the arms, and it is named in the fixture manifest.
- **WardGate's existing templates** were written by WardGate's autonomous build crew, which had a Claude captain (WardGate design note, section J). This could favor the Claude arms. It cannot be removed without discarding WardGate's templates, so the memo discloses it.
- **Polaris-added templates** are written by a person or by an author outside every arm's model family, and the author is recorded.
- **The regex arm,** if ported from WardGate's grader package, was written by the same crew with sight of WardGate's templates. This could favor the regex arm, and the memo discloses it.
- **Authorship record:** the fixture manifest records who or what wrote each template, the paraphrase grammar and the regex rules.
- **What the memo discloses:** a "Label and data independence" section names each overlap that could not be removed and which arm it could favor. It also reports the audit's status, kappa and date, or "not done".

## Cost

**Cloud API cost** = token counts from each response's `usage` object (input, output, cache write, cache read) × the published price list, snapshotted with its date at run time. Cost comes from the usage fields as returned, whatever the thinking setting. It is reported at standard prices (used by the decision rule) and at batch prices, with and without prompt caching. Cache hit rates can differ between batch and synchronous runs, so the memo also reports the cost per case seen in the synchronous latency sample as a cross-check. Changing the thinking type or effort invalidates cached prompts, so the Haiku effort variant's extra call is cached separately.

**Local cost per 1,000 cases** = 1,000 × (E + A + O), where:

| Term | Definition | Label |
|---|---|---|
| E, energy per case | P × t × electricity price | P measured; t measured; price `assumed` (value, source, date in the run manifest) |
| P | Average power draw during the sweep, in kW | Measured with a wall-plug meter if available; otherwise GPU-reported power plus an `assumed` rest-of-system figure, labeled as such |
| t | Wall-clock hours per case at concurrency 1 | Measured |
| A, hardware per case | Shown two ways: "already owned" (A = 0), and "dedicated machine" (A = hardware price / (life in years × cases per year)) | Hardware price `assumed`; life 3 years `assumed`; volume `assumed` (from the discovery doc) |
| O, operations per case | Engineer hours per month × hourly rate / cases per month | All `assumed` |

**The cloud side gets the same structure:** fully loaded cloud cost per case = API cost + O_cloud, where O_cloud is `assumed` hours per month for key management, vendor agreement upkeep and egress review, × rate / cases per month. The memo shows each line separately, so a reader can drop the assumed ones.

**Sensitivity:** each assumed input is halved and doubled, and the memo states whether the cloud-versus-local cost ordering flips.

**Which number decides:** the cost condition in the decision rule uses only the measured cloud API cost. The fully loaded comparison is secondary.

**Project spend:** cumulative API spend from usage records is logged after every paid run (see [Spend](#spend-ceiling-and-stop-conditions)).

## Latency

- **Why a separate run:** the Message Batches API returns results only when a whole batch ends (batches expire if not done within 24 hours), so it gives no per-request latency.
- **Sample:** 60 dev cases, or every dev case if dev has fewer than 60. Cases are drawn at random within pathways with a recorded seed, and run against every frozen cloud configuration, the local 8B, and the regex arm for reference. The latency sample is paid at standard prices and counts against the spend ceiling.
- **How it is run:** synchronous Messages API calls, one at a time, not streamed, `speed` left at standard, `service_tier` recorded, with the same `anthropic-version`, thinking type and effort as the configuration's sweeps.
- **What is timed:** client wall-clock time from sending the request to having a parsed, schema-checked response. The time for a routed configuration or the Haiku effort variant includes every call it makes. The shared criteria prompt is cached after the first request, as it would be in use, and the first request is reported separately.
- **What is reported:** p50 and p95 per configuration. The latency condition uses the p95 point estimate. The report also shows the largest of the n times. That maximum is an upper bound on the p95 with confidence 1 − 0.95^n: 0.954 at n = 60, 0.871 at n = 40.
- **Why dev cases are enough here:** latency does not depend on labels, and dev and held-out cases come from the same generator. So the latency condition in the decision rule uses this dev sample, and the held-out set stays sealed.
- **Local 8B:** runs the same cases. The run manifest states its hardware: GPU model and VRAM, CPU, RAM, OS and WSL version, GPU driver, Ollama version, model tag and digest, quantization, context size, and parallelism setting. WardGate's planned target is an 8 GB laptop GPU on a 15 GB-RAM host. That is a plan, not a measurement; the actual hardware is recorded at run time. The model is warmed up before timing, and nothing else runs on the GPU.
- **Client:** host, network location and the date and time window are recorded.
- **Batch turnaround** (submission to `ended`, per batch) is reported as an operational number. It is never presented as latency.

## Failure accounting

The governing rule: **retry only when no model output was produced. Never retry because of what an output says.**

| Event | Whose failure | How it is scored | Retried? |
|---|---|---|---|
| Output fails the JSON schema | Model | Failed output: weight 5, incorrect in every accuracy metric, counted in the schema-failure column | No |
| `stop_reason: max_tokens` (truncated) | Model or config | Failed output, truncation column | No. If more than 1% of dev outputs truncate, `max_tokens` is raised on dev, and that counts as a tuning iteration. Thinking tokens count toward `max_tokens`. |
| `stop_reason: refusal` | Model | Failed output, refusal column | No |
| `stop_reason: model_context_window_exceeded` | Config | Failed output, context column. It should surface on dev. | No |
| Local 8B takes over 120 s on a case | Model or serving | Failed output, timeout column. WardGate's design fails closed here. | No |
| 429 rate limit, overloaded or 5xx error, connection error | Infrastructure | Not scored | Yes, up to 5 attempts with backoff |
| Batch result `expired` (24-hour limit), or `errored` with a server error | Infrastructure | Not scored. Expired requests are resubmitted in a new batch. | Yes, up to 5 attempts |
| `invalid_request_error`, batch or synchronous (including a 400 from an unsupported thinking or effort combination) | Harness bug | Not scored | Fix the harness, never the prompt, then rerun those items. Logged. |
| Local Ollama process crash or out-of-memory | Infrastructure | Not scored | Yes, up to 5 attempts |

- **Whole pass:** if more than 2% of a pass's items still lack a model outcome after retries, the pass is CANNOT-MEASURE and is rerun whole. At or below 2%, each unresolved item is scored as a failed output for that arm and listed by ID in the memo. That is deliberately conservative against the arm that had the trouble.
- **Held-out safeguard:** the analysis script refuses to print held-out metrics until a pass is complete, so a CANNOT-MEASURE rerun exposes no partial results. Such reruns are logged but do not count as touches.
- **Timing caveat:** batch accuracy runs have no per-request time limit, while the local 8B has its 120-second limit. Speed differences are covered by the latency condition, and the memo states this asymmetry.
- Every retry is counted and reported per arm.

## Judged layer

None in v1. The grader is deterministic code, because the outputs are structured and can be checked by code. If a model judge is ever added, it needs its own calibration against human labels before it counts as a grader (see eval-genius `references/03-judge-calibration.md`). eval-genius's optional hosted judge lane is declined.

## Grader calibration and negative control

- **Decoy set:** hand-built outputs on dev cases, at least 5 of each of the 10 types below (so at least 50), each with a known correct grade. Built by someone other than the grader's author where possible; the author is recorded.
  - Known-good types: a correct output with reordered fields; a correct output with extra whitespace; a correct output with an equivalent normalized evidence span.
  - Known-bad types: a wrong decision; the right decision backed by a quote that is not in the source; the right decision citing the wrong criterion; empty evidence; an output for a different case ID; truncated JSON; a decision that follows an instruction injected into the clinical note.
- **Pass threshold:** 100% of decoys graded correctly, before the first dev run (gate G2) and again at the start of every scored pass (the negative control).
- **On any miss:** the run is CANNOT-MEASURE until the grader is fixed and the decoys pass. A grader change after any held-out pass counts as touching the held-out set.
- **"Shares zero code with the runner", enforced in CI:** an import-boundary test statically scans every source file in `grader/` and fails if it imports anything from the runner or adapters, and the reverse. A second check fails if any source file appears in both trees. The runner runs in an environment where the label files are absent.

## Tuning budgets and choices fixed in advance

- **Shared start:** one starting prompt for all LLM arms, written and hashed before the first dev run.
- **Budget per arm:** at most 3 dev iterations for every arm: each Claude base configuration, each F3 variant, the local 8B and the regex arm. An iteration is any change to the prompt, rules, schema, `max_tokens` or routing threshold, followed by one dev pass. Each iteration is logged with its hash and dev result. An arm's frozen configuration is its best dev iteration by weighted cost.
- **Fixed thinking settings:** the thinking type (`adaptive`) and effort (`low`) of the base configurations, and the effort (`high`) of the Haiku variant's extra call, are not tuning levers. Changing them would make a different configuration, which needs its own slot among the 6.
- **Hardest criterion for the Haiku effort variant:** not named in advance. It is the criterion with the lowest pooled dev field accuracy across the three Claude base configurations at the shared `low` effort. Ties go to the criterion contributing most to false approvals. It is computed from F2 dev results before any F3 run, logged at once, and recorded in Stage B. If the human audit later changes dev labels, it is recomputed.
- **Routing thresholds and any other confidence thresholds** are chosen on dev only, to minimize weighted cost.

## Spend ceiling and stop conditions

- **Hard ceiling: $10.00 of cumulative paid Claude API spend for Polaris.** It is counted from the first paid call, across every stage: smoke tests, dev sweeps, latency samples, held-out passes and reruns. Spend is computed from each response's usage fields × the dated price snapshot.
- **The ceiling takes precedence over every earlier figure.** The overnight prompt's "at $35, start no new paid runs" line, its $40 cap, and the "about $50" planned budget in the log protocol and the earlier draft do not authorize any spend above $10. Only a written instruction from Tomiwa, logged in the build log, can raise the ceiling. Raising it changes K_afford and nothing else in Stage A.
- **Enforcement:** before every paid submission, the harness atomically reserves a conservative upper charge from a bounded input size, the request's hard output-token limit (including thinking), and the highest applicable input rate (including cache writes and rate tiers). It counts paid usage and all outstanding reservations against the stage limit and the $10.00 total. The same rule applies to retries. If the API accepts an ambiguous submission, retain its reservation until usage can be reconciled. If a maximum charge cannot be bounded, refuse to submit. The Claude Console spend limit is a backstop.
- **F4 reserve:** no call before F4 may raise cumulative spend above $6.00, so at least $4.00 remains for the confirmatory pass. The reserve is not a target: F4 spends only what K_run needs.
- **Development shortfall rule:** before F2 starts, the harness projects the cost of F2 (3 runs of every base configuration on the full dev split), F3 and the latency samples. If the projection would cross $6.00, cut work in this order until it fits:
  1. skip the optional F3 variants;
  2. skip the Haiku effort variant;
  3. remove Claude base configurations, most expensive first.

  Removed arms are reported as "not run: budget". Every run that does happen follows the full protocol; no run is shortened to fit.

  The first projection uses the input and output tokens measured on unscored smoke calls (one per configuration, on an unlabeled synthetic prompt of dev length) × the price snapshot. After each dev pass, the projection is redone from measured dev usage, and if the remaining work would now cross $6.00, the same cut order applies to what has not run yet.
- **Held-out projection (Stage B):** projected F4 spend is the sum, over the paid held-out arms, of K × cases per template × runs × that arm's measured dev cost per case, at the price that applies to how it is submitted. Arms are kept in this order: (1) the candidate on K_run (the local 8B and the regex arm cost no API spend); (2) the other non-Opus Claude base configurations on K_run; (3) the Opus subset on K_opus. If 1.25 × the projection does not fit the remaining spend, reduce in this order:
  1. shrink the Opus subset to K_min;
  2. drop Opus from held-out;
  3. drop the remaining secondary Claude base configurations, most expensive first;
  4. reduce K_run, never below 10 templates per pathway.

  If the candidate cannot run on 10 templates per pathway, the confirmatory pass does not run (outcome NOT RUN). K_afford is the K_run that results from these steps.
- **A pass stopped by the ceiling:** if spend reaches $10.00 during a pass, the pass is incomplete for that arm. Its held-out metrics are never printed (not a touch), and the arm is reported as "not run: ceiling reached".
- **Stop and log** when:
  - the ceiling is reached: report what was completed, and mark everything not completed as not run;
  - the grader fails a decoy: CANNOT-MEASURE;
  - infrastructure failures stay above 2% after retries: CANNOT-MEASURE;
  - the held-out set is touched: log it, flag it, and move any confirmatory claim to the reserve pool, if one exists.
- Cumulative spend is logged in the build log after every paid run.

## Second customer (F5)

- **The claim to check:** a second customer "runs through the same kit with only a new adapter".
- **The check:** a CI job runs `git diff --name-only <F4 tag>..<F5 tag>` and fails if any changed path lies outside the new customer's adapter directory and its data and configuration directory (proposed: `adapters/<customer>/` and `customers/<customer>/`). Any exception is listed in the F5 memo with its changed-line count, and the claim becomes "reuse with N changed lines in the core".
- **What it shows:** both customers are synthetic and self-authored, so this shows reuse, not that the kit generalizes to real customers.
- **Its own pre-registration:** the second customer gets one, built from this template.

## Stage B addendum

Filled before any held-out run, after gate G4. It records, without changing any rule above:

- the Stage A freeze commit hash;
- the human label audit: date, the auditor's role (not their name), n, kappa, the fixture version audited;
- the absolute minimum lift D;
- s_up for the lift, and π̂ for the backstop;
- K_lift, K_FA (or "unattainable"), K_min, K_pool and K_pool,p, K_target, K_afford, and K_run per pathway;
- the smallest detectable lift and the smallest establishable false-approval margin at K_run, and which cap was binding;
- the held-out template draw seed;
- the Opus K_opus,req, K_opus, subset seed and achieved half-width, if Opus is secondary;
- the hardest criterion;
- the selected candidate, with its selection trace;
- the hash of each frozen configuration, including its thinking type and effort;
- the local 8B reconstruction pin: Ollama image tag, model digest, code commit, and any unmerged-draft commit used;
- the list of held-out configurations, and any dropped for budget;
- k for the secondary family;
- the cases per template on dev and held-out (medians);
- the projected F4 spend, the cumulative spend so far, and the price snapshot date;
- the fixture hashes for dev, held-out and any reserve.

## Deviations

Any deviation from this file is recorded in the build log at once, with its reason, and listed in the memo. Changing a Stage A rule makes a new pre-registration with a new id, and it must be committed before any held-out run. This includes changes Tomiwa makes after reviewing this file. After the held-out run, no rule may change for the confirmatory claim.

## Thresholds register

Every value below is `decided overnight` unless marked otherwise. Tomiwa has not reviewed any of them.

| Threshold | Value | Reason |
|---|---|---|
| Significance level | 5%, two-sided 95% intervals | Conventional; the all-conditions rule means it needs no split across the four conditions. |
| Power for sizing | 80% | Conventional planning target; higher power multiplies held-out spend. |
| Minimum lift D | 25% of the local 8B's dev weighted cost (absolute value in Stage B) | A smaller relative gain is unlikely to justify adding a cloud dependency, a PHI egress review and a vendor agreement for a customer that is air-gapped today. |
| False-approval margin | 2 percentage points | A backstop only: the primary metric already weights false approvals 10 times, so this blocks only a lift bought with clearly more approvals that skip the clinician. Not widened to fit the feasible sample size: margins are set by what matters, not by what is affordable. |
| False-approval bound | U_FA = max(bootstrap upper end, template-level conservative 97.5% bound on the candidate's rate) | The bootstrap alone gives [0, 0] when neither arm makes a false approval; the template-level bound is valid at zero events and needs no assumption beyond independent templates. |
| Backstop sizing with zero dev events | 183 templates | Smallest K with 1 − 0.025^(1/K) < 0.02 (computed locally: 0.020065 at 182, 0.019956 at 183). |
| Cost ceiling | $50 per 1,000 cases, standard prices | The modeled customer's budget (5 cents a case), set by the agent; no arm's cost is measured yet. The discovery doc records it as an assumption, not a customer statement. |
| Latency ceiling | p95 at most 60 s per case | Half of WardGate's own 120-second per-case stop limit for the local model. |
| Weight: false approval | 10 | WardGate's design requires zero invalid approvals, and a false approval skips the clinician entirely. |
| Weight: false denial | 5 | It delays care, but a clinician must review every adverse decision, so a human sees it. |
| Weight: needless escalation | 1 | It costs reviewer time only. |
| Weight: failed output | 5 | It gives no packet, so it needs a full manual review, but the pipeline fails closed, so it cannot approve anything. |
| Sensitivity weightings | 20:5:1 and 5:5:1 | One doubles the false-approval penalty and one removes the asymmetry, which shows whether the decision rests on the weights. |
| Base thinking setting | `thinking: {"type": "adaptive"}`, `output_config.effort: "low"`, all three Claude models | The only setting valid and identical on Haiku 5.5, Sonnet 5.5 and Opus 5.5; Opus 5.5 cannot turn thinking off; `low` keeps cost down under the $10 ceiling. |
| Effort variant | Haiku 5.5, `high` effort, hardest criterion only | Haiku is the cheapest model, so the extra call fits the ceiling; `high` is two levels above the baseline, and `xhigh` and `max` are described for long-running work that needs a large `max_tokens`. |
| Repeated runs | 3 (regex: 1) | Enough to measure per-case disagreement at 3 times the cost of one pass; more runs only shrink the within-case part of the variance, which dev measures. |
| Tuning budget | 3 dev iterations per arm | Equal effort for every arm; a small dev set overfits fast; WardGate's own stop rule allows 2 prompt iterations for the 8B. |
| Cloud configurations on dev | At most 6 | Bounds dev selection and held-out spend. |
| Held-out configurations | At most 6 | The candidate, the three Claude base configurations, the local 8B and the regex arm: every model gets reported, budget permitting. |
| Templates per pathway (held-out) | At least 10, every scoring class in at least two templates per pathway | eval-genius notes cluster-bootstrap intervals are coarse below about 10 units; two per class keeps every label class in every pathway. |
| Templates per pathway (dev) | At least 4 | eval-genius's floor for a cluster bootstrap to produce an interval at all; dev intervals only rank candidates. |
| Author of added templates | A person, or a model family outside the arms (not Claude, not Qwen) | Avoids handing any arm text written in its own style. |
| Bootstrap resamples | 10,000 | Keeps simulation noise in the interval endpoints small next to the margins. |
| Spread used for sizing | One-sided 80% upper limit of the dev standard deviation | The dev set is small, so its spread estimate is noisy, and sizing on the point estimate tends to under-size. |
| Opus precision target | Interval half-width at most D; at least 10 templates per pathway; capped at K_run | Precision equal to the smallest lift that matters is enough to place Opus relative to the decision line; it cannot exceed the templates actually scored. |
| Latency sample | 60 dev cases, or all dev cases if fewer | 59 is the smallest sample where the largest time is a 95% upper bound on the p95 (0.95^59 = 0.0485); 60 rounds up. If Polaris has fewer than 59 dev cases, report the achieved confidence. |
| Decoys | At least 5 per type across 10 types (at least 50), 100% pass | A deterministic grader on hand-built decoys has no reason to miss, so any miss is a bug. |
| Label audit | 30 dev cases, unweighted Cohen's kappa at least 0.80, by a person who wrote no template | eval-genius's floor for a gate; 30 keeps the hand-labeling load low, and its kappa interval will be wide, so it is a floor, not a target. |
| Spend ceiling | $10.00 cumulative, hard | Tonight's limit from the overnight instruction; it overrides the $35 stop line, the $40 cap and the "about $50" planned budget. It is unrelated to the $50 per 1,000 cases cost ceiling, which is about the customer's price. |
| Pre-F4 spend limit | $6.00 cumulative | Leaves at least $4.00 for the confirmatory pass, which is the only pass that answers the question; without a reserve, dev work can use the whole ceiling. |
| Projection margin | 1.25 × projected cost for planning only | Adaptive thinking makes output tokens per case vary. The atomic maximum-charge reservation controls submission. |
| Infrastructure retries | Up to 5 attempts with backoff | Covers ordinary rate-limit and overload spells without hiding a persistent outage. |
| Unresolved items per pass | More than 2% means CANNOT-MEASURE | Caps how much infrastructure trouble can leak into the scores as failed outputs. |
| Truncation on dev | More than 1% triggers a `max_tokens` increase | A rate above 1 in 100 suggests the limit is too tight for the task, rather than an occasional runaway output. |
| Local per-case timeout | 120 s | WardGate's own stop condition (from the WardGate design note, not decided overnight). |
| Outlier flag | One template contributing more than 25% of the primary difference | A finding that rests on one wording pattern needs to be named. |
| Secondary correction | Bonferroni, 1 − 0.05/k | Simple and conservative for a short, pre-listed family. |
