# How I'd run a model evaluation for a customer, with real numbers

> **Release status: ready for Tomiwa's review, not published.** Byline, final voice and publication venue: TODO (Tomiwa). The second-engagement lines are filled from its committed memo under `customers/invoice/` (merged). Nothing in this post needs a new measurement.
>
> **G4 waived: labels not human-validated (human audit failed, kappa 0.3375)**
>
> All data is synthetic. Polaris modeled a prior-authorization customer; no real client, patient or payer is described.

Start with the customer's decision, not the leaderboard. A cloud model can make fewer mistakes on an offline benchmark and still be the wrong call for a team that runs air-gapped, or that cannot accept the cost. Polaris is a small kit that turns a customer's workflow into a frozen evaluation: a sealed grader, dev and held-out splits, a decision rule written down before any model runs, and a generated memo. The first engagement modeled an air-gapped hospital network (Suncoast Regional Health, from WardGate's design) asking one question: *what would a cloud model buy us?*

The answer on this data was no. Here is how the evaluation got there, what the numbers say, and what they do not.

## 1. Decide what would change the recommendation, before scoring

Before any model saw a labeled case, the [pre-registration](../preregistration.md) fixed:

- **One comparison:** a Claude configuration, picked on dev by a fixed rule, against a local 8B model (a Polaris reconstruction of WardGate's constrained-decoding design worker, `qwen3:8b-q4_K_M` with JSON-schema decoding). It is a reconstruction, not WardGate's code and not any production system.
- **One metric:** weighted errors per 100 cases. A false approval costs 10 because it skips the clinician. A wrong clinician-review routing costs 5, a needless escalation 1 and a failed output 5.
- **Four conditions for a supervised pilot, all required:** a lift whose 95% interval is above zero and whose estimate is at least D, the minimum lift worth a cloud dependency (25% of the local model's dev weighted cost); a false-approval bound below 2 percentage points; at most $50 per 1,000 cases; p95 latency of at most 60 seconds.
- **What no outcome can do:** authorize autonomous deployment, or decide whether clinical text may leave the air gap.

One limit was written down before the first run: with zero false approvals, showing the 2-point margin needs at least 183 held-out templates. The budget allowed 30, so this study could establish or reject the lift but could never support a pilot by itself. Stating that up front meant it could not be discovered afterwards and explained away.

Stage A was frozen at `cc67a2d`. The values computed from dev results (D, sample size, the selected candidate) went into a [Stage B addendum](../stage-b-addendum.md) that Tomiwa approved and that was committed as `f135588` before any held-out case ran.

## 2. Test the grader before testing the models

The grader shares no code with the runner, and a CI test checks imports in both directions. Before any scored run it must grade at least 50 planted good and bad outputs with no mistakes (the set has 60). One pair makes the point: the same note and the same correct decision, once with real evidence quotes and once with a quote that is not in the note. The first passes. The second fails as an ungrounded span and is scored as a failed output. A grader that only checks the final decision would score both as correct.

`python -m grader.cli verify-decoys` reports 60 of 60 today, offline and without an API key.

## 3. Use dev to choose, held-out to confirm

Cases come from 90 synthetic note templates split into disjoint pools: 18 for dev (72 cases), 36 for held-out and 36 for a sealed reserve. Cases from one template share wording, so every interval comes from a cluster bootstrap that resamples whole templates within each clinical pathway. The Claude API has no seed parameter, so each configuration ran three times and each case's score is the mean of its runs. The dev fixture regenerates to the committed hash `9d6906f6…` from a single command.

Dev work selected Sonnet 5.5 (adaptive thinking, low effort, a 1,024-token output cap) as the candidate. Dev also exposed a problem with that cap: Sonnet truncated 88.4% of dev outputs, far above the pre-registered 1% trigger for raising it. Raising it would have cost more than the dev budget allowed, so the cap stayed, and the Stage B addendum lists this as a deviation. Opus 5.5 was dropped from held-out for the same reason.

## 4. The decision, with its evidence

The held-out pass covered 30 templates (10 per pathway), 120 cases and 3 repeats per model arm. Results from [`reports/f4/summary.json`](../../reports/f4/summary.json):

| Condition | Result | Rule | Met? |
|---|---|---|---|
| Lift (local 8B minus Sonnet, weighted errors per 100) | 48.61, 95% interval 29.17 to 68.06 | interval above 0 and estimate at least D = 121.53 | No |
| False-approval bound | 11.57 points (0 candidate templates with a false approval out of 30) | below 2 points | No |
| Cost at standard API prices | $10.68 per 1,000 cases | at most $50 | Yes |
| p95 latency (synchronous dev sample) | 7.68 s | at most 60 s | Yes |

**Pre-registered outcome: LIFT BELOW MINIMUM.** "Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for." The outcome does not change under the two alternative weightings (20:5:1 and 5:5:1), and no single template contributes more than 25% of the difference.

Every arm, weighted errors per 100 held-out cases (lower is better):

| Arm | Per repeat | Failed-output rate per repeat |
|---|---|---|
| Sonnet 5.5 (candidate) | 445.83, 433.33, 437.50 | 89.2%, 86.7%, 87.5% |
| Haiku 5.5 | 500.0, 500.0, 500.0 | 100% |
| Local 8B (reconstruction) | 487.5, 487.5, 487.5 | 97.5% |
| Regex rules (deterministic, one run) | 55.0 | 9.2% |

The regex rules made fewer weighted errors than every model arm. In the pre-listed secondary comparisons (Bonferroni-adjusted, k = 5), regex beat Sonnet by 383.89 per 100 (adjusted interval 320.56 to 441.67). Most model outputs never produced a valid decision, and a failed output cannot approve anything. So zero false approvals in every arm says little about safety here.

The confirmatory pass cost $2.02 against a $2.03 projection. The whole project spent $6.71 under a $10 hard cap.

**Tomiwa's recommendation, in their own words** (confirmed 2026-12-19; it sits beside the pre-registered outcome and does not replace it):

> Today: do not adopt the cloud option, and do not use any of these arms on real requests. On this synthetic data, the regex rules did far better than any model setup tested. The notes are templated, which suits pattern rules, so do not expect the same on real notes.
>
> What would change it: a new pre-registered run on unseen cases, with a token cap that lets models finish and citations located by the verifier, where a model beats the regex rules; labels checked by someone qualified; and a check on less templated notes.
>
> Not supported by this run: any claim about how good Sonnet or Haiku are at this task. At a 1,024-token cap, most of their failures are cutoffs.

## 5. Report the gate that failed

One gate failed. A person who had written no templates hand-labeled 30 dev cases, and their agreement with the generated labels had to reach a Cohen's kappa of 0.80. It came in at 0.3375. The auditor reported no domain knowledge, and the audit was not fully blind. Rather than quietly proceed, the pre-registration was amended ([Amendment 1](../preregistration.md#amendment-1-gate-g4-waived-not-passed), `d973f3b`): the gate is **waived, not passed**, and every downstream result carries the label at the top of this post. No result here is human-validated.

The same honesty applies to the review after the run. The memo has a section of exploratory checks over the saved outputs, and they were done by an AI reviewer (Claude), not by a person. A human hand review of the failures has not been done. Exploratory findings are not results, so they do not appear here as results. They shape the questions for a future pre-registered study:

- Does raising the output cap so models can finish change the ranking against the regex rules?
- Does a verifier that locates quoted evidence by text, rather than requiring exact character offsets, change which outputs count as grounded?
- Do the labels hold up when someone with domain knowledge reviews them, and on less templated notes?

## 6. Run a second customer through the same kit

A second synthetic customer, invoice extraction, asked a narrower question: can a new workload run through the kit's transport layer — the case contract, the egress gate, the local backend and the envelopes — with only a new adapter? The rule was pre-registered in [a second pre-registration](../../customers/invoice/preregistration-v2.md) before the rerun, then checked mechanically: diffing the F4 base (`0cf9a22`, the PR 5 merge) against the F5 head shows **zero kit-code lines changed** outside the customer's adapter and data folders. The one declared exception is `.github/workflows/ci.yml`, the 18-line job that runs the check itself. Per the pre-registered rule, the claim — "a second customer runs through the same kit with only a new adapter" — holds for the transport layer. The rerun put 6 hand-written invoice cases through the same transport calls the WardGate drivers use: 6 reached the transport, 6 schema-valid, **6 of 6 exact matches**, at 0 USD ([`customers/invoice/result.json`](../../customers/invoice/result.json)). The WardGate drivers, grader and memo generator were not reused. Both customers are synthetic and self-authored, so passing this check shows reuse, not that the kit generalizes to real customers — and six cases carry no statistical weight about model quality on invoices.

## 7. Say when the result applies

This evaluation used synthetic cases, a reconstructed local baseline and labels that did not pass a human audit. It can tell a customer what to investigate next. It cannot tell them to deploy. A real decision needs their compliance team's answer on whether any cloud vendor is allowed, their own de-identified cases with known outcomes under a new pre-registration, labels checked by someone qualified and, for the false-approval margin, a held-out set of at least 183 templates.

## Who did what

AI coding agents (Claude models in Cursor and Claude Code) wrote the code, ran the evaluation and drafted the documents under Tomiwa's delegation. The Stage A criteria were decided by an agent and have not been reviewed by Tomiwa. Tomiwa decided Amendment 1, approved Stage B and the held-out spend, and confirmed the recommendation quoted above. Tomiwa's predicted winner was not recorded before the run.

## Links

- Engagement 1, WardGate prior authorization (synthetic): decision memo [`reports/f4/memo.md`](../../reports/f4/memo.md) ([HTML](../../reports/f4/memo.html)), with its [pre-registration](../preregistration.md), [Stage B addendum](../stage-b-addendum.md) and [discovery brief](../discovery.md)
- Engagement 2, invoice extraction (synthetic): decision memo [`customers/invoice/memo.md`](../../customers/invoice/memo.md), pre-registrations [v2](../../customers/invoice/preregistration-v2.md) and [v1](../../customers/invoice/preregistration.md)
- Data: the dev split regenerates from the repository. The pre-registration says held-out case text is published after the run. It has not been: in this distribution, held-out and reserve case text, labels, split membership, the fixture seed and the generation machinery that could derive them are all withheld (see the manifest's `public_release` note), and the raw model outputs stay private until Tomiwa decides otherwise.
- Code: `PENDING: public repository URL` (the repository is private; see [the release checklist](README.md#publication-blockers))
- Demo video (5 minutes): `PENDING: hosting URL` (built artifact `.polaris/f6/demo/polaris-demo.mp4` with `demo_manifest.json`, local only; script: [`demo-script.md`](demo-script.md))
