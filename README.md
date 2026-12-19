# Found Verdict: the evaluation framework a customer runs before choosing Claude

> **One line:** A reusable, open-source kit that takes a customer's real workflow, turns it into a held-out eval set with a sealed grader, runs Claude models against the customer's current baseline, and produces a decision memo covering accuracy, cost, latency and failure modes. The first engagement is WardGate's prior-authorization workload.

## Status

Proposed. No runs yet, so there are no results to report.

## The engagement

1. **Discovery:** "The customer" (WardGate's hospital persona) runs air-gapped, but wants to know what a cloud model would buy them. The discovery doc records their constraints, what counts as success, and what would make them say no.
2. **Pre-register:** before running anything, write down the metric, the margin that counts as a win, and the stop conditions. WardGate set this precedent: it pre-registered SLA-14 and disclosed the miss.
3. **Run:** Haiku 5.5, Sonnet 5.5 and Opus 5.5 against the local 8B and the regex baseline, on the same held-out set and the same sealed grader.
4. **Decide:** a memo that recommends a configuration (for example "Haiku with a Sonnet fallback on abstains") with the cost per 1,000 cases and the remaining risk, plus a plain statement of when *not* to use the cloud model.

## Architecture

```
customer workflow (WardGate fixtures, synthetic only)
        |
  [adapter]  maps the customer's inputs to a task spec (JSON schema + rubric)
        |
  [runner]   one interface, many backends:
               - claude:  Messages API, structured outputs, tool use, prompt caching
               - claude-batch: Message Batches API for the full held-out sweep
               - local:   Ollama 8B (existing WardGate worker)
               - baseline: regex / rules
        |
  [grader]   sealed, shares zero code with the runner (reuse WardGate's rule)
        |
  [analysis] paired bootstrap, per-criterion breakdown, cost and latency, failure taxonomy
        |
  [memo]     generated Markdown + HTML decision memo, customer-readable
```

**Claude features to use and understand deeply** :
- Structured outputs / JSON schema adherence, and what happens when the schema is violated
- Prompt caching for the long, shared criteria prompt, measured as cost before and after
- Message Batches API for the eval sweep, measured as cost and turnaround
- Extended thinking on the hardest criterion only, measured as lift versus cost
- Citations or span grounding, matched against WardGate's verbatim span verifier
- Model routing: a cheap model first, escalate on low confidence or abstain

## Milestones

| # | Milestone | Done when |
|---|---|---|
| F0 | Engagement template | `discovery.md`, `success-criteria.md`, `memo.md` templates exist and are filled in for WardGate before any model runs |
| F1 | Claude backend | Claude runner passes WardGate's existing contract tests and redaction gate (synthetic data only) |
| F2 | Sweep | All backends run on the held-out set, 3 seeds, results committed with raw transcripts |
| F3 | Analysis | Paired CIs per model versus baseline, cost per 1,000 cases, p50/p95 latency, failure taxonomy |
| F4 | Optimization pass | Caching, batching, routing; each change measured against F2, kept or reverted on the numbers |
| F5 | Generalize | A second, unrelated "customer" (for example invoice extraction from Backrooms' synthetic data) runs through the same kit with only a new adapter |
| F6 | Ship | Public repo, demo video (5 min), write-up, memo for both engagements |

F5 matters: it shows the kit is reusable across customers, not built around one workload.

## Evaluation rules (non-negotiable)

- Pre-register the metric and the win margin in a committed file before the first scored run. Never move the target after seeing results.
- Held-out set is never used for prompt tuning. Tune on dev only.
- Report every model, including the ones that lose. If Claude does not beat the baseline on some criterion, the memo says so.
- All data synthetic. State that on the README and the memo.
- Cost numbers come from the API usage fields, not from estimates.

## Deliverables

- Public repo with one-command reproduction
- Two decision memos (WardGate, second customer)
- A 5-minute demo video: discovery, run, memo
- A public post: "How I'd run a model evaluation for a customer, with real numbers"

## Risks and honest limits

- WardGate's premise is air-gapped. Frame the Claude arm as "what the cloud option would buy you," not as a change to the product.
- Synthetic data limits external validity. Say so plainly.
- API spend: cap it in config, use Haiku and batches for sweeps, keep the full Opus runs to the smallest sample that answers the question.
