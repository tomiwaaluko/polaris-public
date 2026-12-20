# Polaris: the evaluation framework a customer runs before choosing Claude

> **One line:** A reusable, open-source kit that takes a customer's real workflow, turns it into a held-out eval set with a sealed grader, runs Claude models against the customer's current baseline, and produces a decision memo covering accuracy, cost, latency and failure modes. The first engagement models a prior-authorization customer (WardGate's hospital persona) on synthetic data.

## Status

The first engagement ran to completion. Dev-selected Sonnet 5.5 was scored once on the held-out split and the frozen decision rule returned **LIFT BELOW MINIMUM — do not adopt**: the lift over the local baseline was real but below the pre-registered minimum worth paying for, and the false-approval bound was unattainable at the affordable size. Every result carries the exact gate label **G4 waived, not passed: labels are not human-validated**. Read the [release write-up](docs/release/write-up.md), the [WardGate decision memo](reports/f4/memo.md) and the [second-customer memo](customers/invoice/memo.md); the ~4.4-minute demo is on the [v0.1.0 release](https://github.com/tomiwaaluko/polaris-public/releases/tag/v0.1.0).

## Public snapshot

- **Fresh history.** This repository is a single-import public snapshot of a private development repository. Commit SHAs, dates, PR numbers and branch names cited inside docs and reports refer to that private history and will not resolve here.
- **Held-out and reserve material is withheld.** Only the dev fixture is public: `customers/wardgate/data/dev/` ships 72 cases, and `python -m customers.wardgate.cli generate --dev-only` regenerates them byte-identically to the digests sealed in `customers/wardgate/manifest.json`. The held-out and reserve template bodies and injection payloads are withheld (`style: "withheld"` in `customers/wardgate/templates.py`), and so are the fixture seed, the seeded split-assignment machinery, split membership, and every per-case or per-template label for those splits — neither case text nor label metadata can be derived from this release. See the manifest's `public_release` note. This is a documented deviation from the pre-registration's "publish held-out text after the run" line.
- **License.** [MIT](LICENSE) for this repository's original work; see [NOTICE](NOTICE) for upstream credit.
- **All data is synthetic.** No real patient, payer or claims data exists anywhere in this repo.

## The engagement

1. **Discovery:** "The customer" (WardGate's hospital persona) runs air-gapped, but wants to know what a cloud model would buy them. The discovery doc records their constraints, what counts as success, the price and speed they would accept, and what would make them say no. No interview took place: every answer comes from WardGate's design or is an assumption, and each is labeled.
2. **Pre-register:** before any model runs on labeled data, write down and commit the metric, the decision rule, the error weights, how the sample size will be chosen, and the stop conditions. A negative result only counts if the bar was fixed first.
3. **Run:** Haiku 5.5, Sonnet 5.5 and Opus 5.5, the local 8B and the regex baseline are tuned on the dev split only, with the same tuning budget each, and then frozen. The local 8B is a Polaris reconstruction of the constrained Qwen worker in WardGate's constrained-decoding design, because WardGate's main branch has no worker package. Each frozen configuration is scored once on the held-out set, with the same sealed grader.
4. **Decide:** a memo applies the pre-registered decision rule. At best it supports a supervised pilot of one configuration (for example, a cheaper model with a fallback to a stronger one on abstains) on the customer's own de-identified cases, with its cost per 1,000 cases and the remaining risk. Otherwise it recommends against the cloud model. It never recommends autonomous deployment, and it always states plainly when *not* to use the cloud model.

## Architecture

```
customer workflow (WardGate fixtures, synthetic only;
                   dev / held-out splits from disjoint templates,
                   plus a reserve pool if one is built before dev)
        |
  [adapter]  maps the customer's inputs to a task spec (JSON schema + rubric)
        |
  [runner]   one interface, many extractor backends:
               - claude:  Messages API, structured outputs, tool use, prompt caching;
                          adaptive thinking at low effort; also runs the small
                          synchronous latency sample
               - claude-batch: Message Batches API for the dev and held-out sweeps
                          (cost and turnaround only; batches give no per-request latency)
               - local:   Ollama 8B, a Polaris reconstruction of WardGate's constrained-decoding design
                          (qwen3:8b-q4_K_M, JSON-schema decoding), on stated hardware
               - baseline: regex / rules
        |
  [policy]   one fixed span-grounding and payer-rule step for every arm,
             so the arms differ only in the extractor
        |
  [grader]   sealed, shares zero code with the runner (WardGate's isolation rule),
             enforced by an import-boundary test; must pass a decoy set first
        |
  [analysis] repeated runs averaged per case, cluster bootstrap over templates,
             confusion matrices with error weights, cost per 1,000 cases (cloud and local),
             p50/p95 latency, failure table
        |
  [memo]     generated Markdown + HTML decision memo, customer-readable
```

**Claude features to use and understand deeply:**
- Structured outputs / JSON schema adherence, and what happens when the schema is violated (it is scored as a failed output, not retried)
- Prompt caching for the long, shared criteria prompt, measured as cost before and after on dev
- Message Batches API for the sweeps, measured as cost and turnaround
- Adaptive thinking and effort: every base configuration uses adaptive thinking at `low` effort, the one setting valid on all three 5.5 models. Opus 5.5 cannot turn thinking off, and none of the three accepts a fixed thinking budget, so no arm runs without thinking. One variant raises Haiku's effort to `high` on the hardest criterion only, picked from dev results by a pre-registered rule, and is measured as lift versus cost
- Citations or span grounding, checked by the shared verbatim span verifier
- Model routing: a cheap model first, escalating on low confidence or abstain, with the threshold set on dev

## Success criteria and decision rule (Stage A, frozen)

> Decided by the agent overnight, not reviewed by Tomiwa.

The full rule, with a one-line reason for every threshold, is in [`docs/preregistration.md`](docs/preregistration.md). Its structure comes from the [eval-genius](https://github.com/alexgreensh/eval-genius) pre-registration template (Apache-2.0). It is frozen before the first scored run, meaning the first time any model runs on labeled data, dev included. If Tomiwa changes a rule after reviewing it, that makes a new pre-registration, committed before any held-out run. In short:

- **The question:** on synthetic WardGate cases, is the cloud option worth a supervised pilot?
- **One primary comparison:** one cloud configuration, picked on dev by a fixed rule, against the local 8B reconstruction, on the held-out set.
- **One primary metric:** weighted errors per 100 cases. A false approval counts 10, a false denial 5, a needless escalation 1 and a failed output 5. Every arm also reports its full confusion matrix: how often each system decision met each correct answer.
- **The decision rule:** the memo supports a supervised pilot only if all four conditions below hold.

| Condition | Rule | Why this value |
|---|---|---|
| Lift | Fewer weighted errors than the local 8B: the 95% interval is above zero, and the estimate is at least 25% lower | A smaller gain is unlikely to justify a cloud dependency for a customer that is air-gapped today |
| False approvals | No more than 2 percentage points above the local 8B, judged by a bound that stays valid when no false approvals are seen | A backstop, so a lift cannot be bought with approvals that skip the clinician |
| Cost | At most $50 per 1,000 cases at standard API prices | The modeled customer's budget, set by the agent and recorded as an assumption in the discovery doc |
| Latency | p95 of at most 60 seconds per case | Half of WardGate's own 120-second limit per case |

- **A known limit, stated before any run:** showing a 2-point false-approval margin takes at least 183 held-out templates with zero false approvals. Even counting every case as independent, a hypothetical zero-event sample of 80 independent cases only bounds the rate at 4.5 points. So at the sizes the budget allows, the study can establish or reject the lift but cannot by itself support a pilot, and the memo reports the bound it reached.
- **The outcomes:** if any condition fails, the memo names it and recommends against moving forward. If the lift is not shown, the memo says "do not use the cloud model for this workload" and states the smallest lift the study could have detected. If the confirmatory run never happened (for example, the human label audit was not done), the memo makes no recommendation.
- **Everything else** (the other models, the regex comparison, per-criterion and per-pathway breakdowns, caching and effort effects) is labeled secondary or exploratory and cannot change the recommendation.
- **Predicted winner and why:** TODO (Tomiwa)

## How the evaluation is designed

**Dev and held-out stay separate.** Each split is built from its own set of note templates. WardGate's generator has 8 templates per pathway in each split, so Polaris adds held-out templates before the first dev run to reach at least 10 per pathway. Added templates are written by a person or by a model family outside the arms. All tuning, model selection, sizing and latency measurement use dev only. Each frozen configuration is scored on the held-out set once. Any other contact with the held-out set is logged at once and flagged in the memo, and a confirmatory claim then needs a reserve pool sealed before dev, if one exists.

**How many cases.** Before the held-out run, dev results set the sample size: the number of templates needed to detect the minimum lift with 80% power, from a formula checked against a simulation of the exact analysis. Sizing uses no paid API calls. The size actually run is capped by the held-out pool and the budget, and never drops below 10 templates per pathway. Whenever a cap binds, the memo states the smallest lift and the smallest false-approval margin the study could establish. Opus runs on the full held-out set only if it is the selected configuration. Otherwise it runs on the smallest subset that pins its result down to within the minimum lift, capped at the templates actually scored, and the memo says when that precision was not reached.

**Repeated runs, not seeds.** The Claude Messages API has no seed parameter, and from API version 2026-10-21 it rejects `temperature`, `top_p` and `top_k` (checked against Anthropic's documentation on 2026-12-19). Adaptive thinking also varies from request to request. So each configuration runs three times (the deterministic regex baseline runs once), and each case's score is the average of its runs. Three runs of 100 cases still count as 100 cases for the statistics, not 300.

**Cases come in families.** Cases rendered from the same template share wording and evidence layout, so their errors are not independent. Every case is tagged with its template. Confidence intervals come from a cluster bootstrap that resamples whole templates within each clinical pathway.

**Not all errors cost the same.** Approving a request that does not meet the payer's criteria is the worst error, because no clinician sees it. An erroneous clinician-review disposition adds delay and is counted in the synthetic false-denial bucket. A needless escalation costs reviewer time. The weights above encode that. The memo shows every arm's confusion matrix and re-checks the result under two other weightings.

**Labels and fairness between arms.** Labels come from the generator's record of the facts it planted, checked against the grader's own implementation of the written payer policy. They do not come from the regex rules, and no model under test writes, paraphrases or labels any case. A person who did not write the templates hand-labels 30 dev cases blind, and their agreement with the generated labels must reach a Cohen's kappa of 0.8. Dev runs may start before that audit on provisional labels, but the audit must pass before the sample size is frozen and before anything runs on the held-out set. If it fails, the fixture is fixed, affected dev results are redone, and selection and sizing are recomputed. A missing audit is never reported as passed. In this study the audit failed (kappa 0.3375) and was not repeated; [Amendment 1](docs/preregistration.md#amendment-1-gate-g4-waived-not-passed) waives the gate openly, so every Stage B, F4 and memo result carries "G4 waived: labels not human-validated (human audit failed, kappa 0.3375)". Where independence cannot be fully achieved (WardGate's templates were written by an agent crew led by Claude), the memo says which arm that could favor.

**The local baseline is a reconstruction.** WardGate's main branch (private repository, read 2026-12-19) has no worker package; its M3 worker exists only on an unmerged draft. Polaris builds the local arm from the published settings of WardGate's constrained-decoding design and calls it a reconstruction everywhere. Parity with any WardGate worker or any production system is not claimed, and the recommendation covers this synthetic comparison only.

**Cost on both sides.** Cloud cost comes from the token counts in each API response times the dated price list. Local cost per 1,000 cases adds electricity, hardware (shown both as already owned and as a dedicated machine) and operations time, with every input labeled measured or assumed. The cloud side gets an operations line too. The memo shows whether the comparison flips when the assumed inputs change.

**Latency.** A batch reports results only when the whole batch is done, so it says nothing about per-case speed. p50 and p95 latency come from a separate synchronous run on dev cases (60, or all of them if dev has fewer), sent one at a time. The local 8B runs the same cases, and its hardware is stated.

**Failures count.** Invalid JSON, truncated output, refusals and local timeouts are scored as failed outputs and shown in a failure-rate column of their own. Only infrastructure errors that never produced an answer (rate limits, server errors, expired batch requests) are retried, up to five times. A run with more than 2% of cases still unresolved is thrown out and rerun whole.

**Checking the grader.** Before any scored run, the grader must grade a set of at least 50 planted good and bad outputs with no mistakes. For example, a correct decision backed by a quote that is not in the note must fail. A CI test that scans imports in both directions enforces that the grader shares no code with the runner.

**Equal effort per arm.** Every arm gets at most three tuning rounds on dev, and each round is logged. Thinking settings are fixed, not tuned. The "hardest criterion" for the higher-effort variant is picked from dev results by a fixed rule, before any held-out run.

**A hard spend ceiling.** Cumulative paid API spend for Polaris is capped at $10. This ceiling overrides every earlier budget figure: the "stop new paid runs at $35" line, the $40 cap and the "about $50" planned budget in earlier instructions. (The $50 per 1,000 cases cost ceiling above is a different rule, about the customer's price.) Dev work stops at $6 so at least $4 remains for the held-out run. When money runs short, whole arms are dropped (most expensive first) rather than run at lower quality, and each dropped arm is reported as not run.

## Milestones

| # | Milestone | Done when |
|---|---|---|
| F0 | Engagement template and pre-registration | [`docs/discovery.md`](docs/discovery.md) and [`docs/memo.md`](docs/memo.md) exist and are filled in for synthetic WardGate with results pending; Stage A of [`docs/preregistration.md`](docs/preregistration.md) is frozen and committed before any model runs on labeled data (decided by the agent overnight; Tomiwa's review pending) |
| F1 | Backends and grader gates | The Claude runner and the local reconstruction pass Polaris's own contract tests on synthetic data (WardGate's main branch has no worker or redaction-gate tests to reuse); failures are handled by the pre-registered rules; the held-out pool has at least 10 templates per pathway; the grader passes 100% of its decoys; the import-boundary test passes in CI |
| F2 | Dev sweep | All backends run on the dev split, 3 repeated runs each (1 for the deterministic regex), Claude at the shared low-effort setting; per-case results, cost from API usage fields, failure rates and the synchronous latency sample are recorded; results are labeled provisional until the human label audit passes; the held-out set is untouched |
| F3 | Optimization on dev, then freeze | Caching, batching, routing and the higher-effort Haiku variant are each measured against the F2 dev numbers and kept or reverted on dev results, within each arm's tuning budget; configurations are frozen; the human label audit has passed; the Stage B addendum (sample size, caps, smallest detectable lift, selected configuration, projected spend) is committed before any held-out run |
| F4 | Confirmatory held-out run and analysis | Each frozen configuration is scored once on the held-out set (3 repeated runs, 1 for the regex; Message Batches API); paired cluster-bootstrap intervals, confusion matrices, cost per 1,000 cases (cloud and local), p50/p95 latency and the failure table are produced; the decision rule is applied as written, with results committed alongside raw transcripts |
| F5 | Generalize | A second, unrelated "customer" (for example invoice extraction from Backrooms' synthetic data) runs through the same kit; a CI check shows zero changed lines outside that customer's own adapter and data directories, and any exception is listed with its line count |
| F6 | Ship | Public repo, demo video (5 min), write-up, memo for both engagements |

F5 tests reuse: whether the kit runs a second workload without changes to its core. Both customers are synthetic and self-authored, so passing F5 shows reuse, not that the kit generalizes to real customers.

## Evaluation rules (non-negotiable)

- Pre-register the metric, the decision rule, the error weights, the sample-size method and the stop conditions in a committed file before the first scored run (any model run on labeled data, dev included). Values those rules compute from dev results go in an addendum committed before the held-out run. Never move the target after seeing results.
- Tune on dev only. Score the held-out set once per frozen configuration. Any other contact with the held-out set is logged at once and flagged in the memo, and a confirmatory claim then needs a reserve pool sealed before dev.
- One primary comparison and one primary metric. Everything else is labeled secondary or exploratory and cannot change the recommendation.
- Every arm gets the same tuning budget on dev.
- Report every model, including the ones that lose. If Claude does not beat the baseline on some criterion, the memo says so.
- No result authorizes autonomous deployment. The strongest outcome supports a supervised pilot on the customer's own de-identified cases.
- The independent human label audit is never reported as passed when it did not pass. A waiver needs a committed amendment to the pre-registration, and the waived result is labeled on every report.
- All data synthetic. State that on the README and the memo.
- Cloud cost numbers come from the API usage fields, not from estimates. Local cost uses the stated method, with every input labeled measured or assumed.
- API spend is capped at $10 cumulative in config, and runs stop at the cap.

## Deliverables

- Public repo with one-command reproduction
- Two decision memos (WardGate, second customer)
- A 5-minute demo video: discovery, run, memo
- A public post: "How I'd run a model evaluation for a customer, with real numbers"

## Risks and honest limits

- WardGate's premise is air-gapped. Frame the Claude arm as "what the cloud option would buy you," not as a change to the product.
- The local arm is a Polaris reconstruction of WardGate's constrained-decoding design worker, not WardGate's code and not any production system. Results compare against that reconstruction only.
- Synthetic data limits external validity. Say so plainly.
- The study may be too small to see the minimum lift, and at any size the $10 ceiling is likely to allow, it is too small to show the 2-point false-approval margin. The memo states the smallest lift and margin it could detect, and reports a null result as "not established", not "no difference".
- Labels and templates come from the same project as the arms. Where the data could favor one arm (for example, template text written by a Claude-led agent crew), the memo discloses it.
- The independent human label audit needs a person. It failed here and the gate was waived, not passed, so no result is human-validated.
- Local cost rests on assumed inputs (hardware price, electricity price, operations time). The memo shows how the comparison moves when they change.
- Both customers are self-authored, so F5 shows reuse, not generality.
- API spend: a $10 hard ceiling, with batches for the sweeps, a reserve for the held-out run, and Opus on the held-out set only at the size the sizing step says answers the question.
