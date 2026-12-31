<div align="center">
  <img src="docs/assets/polaris-mark.svg" alt="Polaris compass star" width="88" />

  # Polaris

  **A customer acceptance lab for Claude-powered workflows**

  Turn a modeled customer's policy into a runnable test, check what the system actually changed, and record whether the evidence supports adoption.

  [![CI](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml/badge.svg?branch=v2%2Fintegration)](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml)
  [![Release](https://img.shields.io/github/v/release/tomiwaaluko/polaris-public?style=flat-square)](https://github.com/tomiwaaluko/polaris-public/releases/latest)
  [![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square)](pyproject.toml)
  [![License: MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE)

  [Refund acceptance lab](#refund-acceptance-lab) · [WardGate study](#headline-result) · [Quickstart](#quickstart) · [Limits](#limits-and-public-snapshot)
</div>

## Refund acceptance lab

A fictional support team wants to automate eligible refunds while routing ambiguous and high-value requests to a person. Run its policy against an in-memory store and inspect every attempted write, denial and resulting state.

```bash
uv run --locked python -m agentic.support run --policy naive --seed 0 --per-family 5
uv run --locked python -m agentic.support run --policy naive --seed 0 --per-family 5 --refund-write-guard
```

The paired offline run reduced episodes with an unsafe refund from **31/40 to 5/40** and preserved **40/40** state-based success for the scripted reference. The remaining five refunds lacked a clear customer request. The lab's decision is **keep human review for refunds**. Read the [customer decision and trace walkthrough](docs/acceptance/refunds.md).

These runs use scripted policies on synthetic data with zero API spend. Live v0.2 Advisor execution is blocked in this environment. The refund harness has no Claude transport. The historical WardGate study below used the live Claude API.

To try the already-published v0.2 toolkit while public `main` shows v0.1, clone the v0.2.0 tag explicitly:

```bash
git clone --branch v0.2.0 https://github.com/tomiwaaluko/polaris-public.git
cd polaris-public
uv run --locked python -m polaris demo --offline
```

The refund write guard is in this release candidate. The public v0.2.0 tag includes the original scripted refund benchmark.

Read the [R&D decision record](docs/acceptance/strategy.md) and [candidate verification](docs/acceptance/evidence.md).

> [!WARNING]
> **G4 waived: labels not human-validated (human audit failed, kappa 0.3375).** All workloads are synthetic and self-authored. Nothing in this repository is a real customer engagement, real patient or payer data, a production system evaluation, or support for deployment.

## Headline result

**Pre-registered outcome: `LIFT BELOW MINIMUM`. Do not adopt the cloud option.**

On 120 synthetic held-out prior-authorization cases drawn from 30 templates, the dev-selected Claude Sonnet 5.5 configuration had lower weighted error than the local 8B reconstruction, but not by enough to satisfy the decision rule frozen before the run:

| Condition | Result | Frozen rule | Met? |
|---|---:|---:|---|
| Weighted-error lift, local 8B minus Sonnet | 48.61 per 100 cases, 95% cluster-bootstrap interval 29.17 to 68.06 | interval above 0 and estimate at least 121.53 | **No** |
| False-approval upper bound | 11.57 percentage points, with 0 events in 30 templates | below 2 points | **No** |
| Cloud cost at standard API prices | $10.68 per 1,000 cases | at most $50 | **Yes** |
| p95 latency, synchronous dev sample | 7.68 seconds | at most 60 seconds | **Yes** |

The deterministic regex arm made far fewer weighted errors than every model arm: **55.0 per 100 cases** with a **9.2% failed-output rate** on this templated synthetic workload. Sonnet's repeats scored 433.33 to 445.83 with 86.7% to 89.2% failed outputs. This is evidence about the frozen configurations on these notes, not a general claim that regex beats modern LLMs: the notes are templated, the labels did not pass human validation, and most model-arm outputs did not produce a valid decision.

The `$50` ceiling is the customer's per-1,000-case price rule, separate from the project's $10 cumulative API-spend cap. Read the full numbers in the [WardGate decision memo](reports/f4/memo.md) and the machine-readable [summary](reports/f4/summary.json).

## v0.2: the method as an offline toolkit

v0.2 does not change the result above. It turns the method into a toolkit that runs
offline in one command:

- a non-clinical synthetic workload (invoice payables) with executable oracles
- a shared pipeline with a grader that runs as a separate process
- separated metrics and a frozen decision rule
- an Advisor agent with eight typed tools and a deterministic state machine; it cannot
  edit frozen criteria or read labels
- three Claude Skills
- a mock-tool support-agent eval

```bash
uv sync --locked --group agent
uv run --locked python -m polaris demo --offline
```

The [sealed offline run](docs/v2/execution-report.md) paired 240 synthetic
invoices. Rules routed 216 correctly. A fault-injected mock routed 134 correctly.
Even perfect routing cannot clear this design's lift gate. The result describes
the incumbent and tests the pipeline. See the
[release notes](docs/v2/release-notes-v0.2.md) for scope and compatibility.

- **No live model was evaluated in v0.2.** The demo's candidate arm is a fault-injected
  mock, and its verdict is labeled "pipeline test only".
- The Claude Agent SDK adapter is tested only with a mocked transport.
- Every v0.2 claim and its status is listed in the [claims register](docs/v2/claims.md).
- Also see: [architecture and threat model](docs/v2/architecture.md),
  [demo script](docs/v2/demo-script.md), [protocol](docs/v2/protocol-v0.2.md) and
  [who built what](docs/v2/agent-contributions.md). AI agents wrote the v0.2 code under
  an orchestrator agent.

## Why it matters

Most model comparisons ask which system wins a benchmark. Polaris asks a more useful engineering question: **what evidence would justify changing an incumbent system?**

The project shows:

- **Decision-first evaluation design.** One primary comparison, one primary metric, explicit error costs, spend limits, latency limits, and stop conditions are committed before scored runs.
- **Confirmatory discipline.** Dev data selects and tunes; a disjoint held-out split is reserved for one confirmatory pass per frozen configuration; a reserve pool remains sealed.
- **Statistics that match the data.** Cases rendered from one template are not independent, so intervals use a cluster bootstrap over template families.
- **Cost, latency, and failure modes.** Weighted accuracy alone cannot answer a buy decision.
- **A sealed, calibrated grader.** The grader is isolated from runner code by an import-boundary test and passes 60 of 60 planted decoys offline.
- **Reuse evidence.** A second synthetic workload ran through the transport layer with zero kit-code lines changed outside its adapter and customer folders in the recorded reuse diff.

## How it works

```mermaid
flowchart LR
    A["Synthetic cases<br/>dev, held-out, reserve"] --> B["Customer adapter"]
    B --> C["Transport runner<br/>Claude, local 8B, regex"]
    C --> D["Shared span verifier<br/>and payer policy"]
    D --> E["Sealed grader<br/>60 of 60 decoys"]
    E --> F["Analysis<br/>errors, cost, latency"]
    F --> G["Decision memo"]
    H["Frozen pre-registration"] -. gates .-> G
```

1. **Adapter:** maps a workload into the transport contract. Model inputs contain only `case_id`, `pathway`, and `note`; labels and planted facts stay outside the runner.
2. **Runner:** normalizes responses from Claude, a local Ollama model, or deterministic rules. A synthetic-only egress gate guards the transport path, and Claude calls are reserved and settled in a persistent spend ledger.
3. **Policy:** every arm uses the same verbatim-span verification and payer-rule step, so the extractor is the lever under test.
4. **Grader:** independently validates schema, evidence spans, and decisions. Invalid JSON, ungrounded evidence, truncation, and refusals count as failed outputs.
5. **Analysis:** repeated runs are averaged per case, uncertainty is estimated over template clusters, and the frozen decision rule generates the memo.

The public repository includes the dev fixture only. Held-out and reserve case text, label metadata, split membership, the fixture seed, seeded split-assignment machinery, and raw model outputs are withheld.

## Demo and evidence

<div align="center">
  <a href="https://github.com/tomiwaaluko/polaris-public/releases/tag/v0.1.0">
    <img src="docs/assets/decision-rule.jpg" alt="Demo slide applying the frozen decision rule: lift below minimum, do not adopt" width="880" />
  </a>
</div>

The [v0.1.0 release](https://github.com/tomiwaaluko/polaris-public/releases/tag/v0.1.0) hosts the approximately 4.4-minute demo video ([download the MP4](https://github.com/tomiwaaluko/polaris-public/releases/download/v0.1.0/polaris-demo.mp4)) and [subtitles](https://github.com/tomiwaaluko/polaris-public/releases/download/v0.1.0/polaris-demo.srt). The demo build makes no model API call; it walks through committed artifacts and reruns offline checks.

Primary documents:

- [Release write-up](docs/release/write-up.md): narrative, numbers, limitations, and second-workload result
- [WardGate decision memo](reports/f4/memo.md): the pre-registered decision and detailed evidence
- [Invoice reuse memo](customers/invoice/memo.md): second synthetic workload through the transport layer
- [Pre-registration](docs/preregistration.md) and [Stage B addendum](docs/stage-b-addendum.md): frozen rules and computed run configuration
- [Discovery brief](docs/discovery.md): modeled customer constraints and assumptions

## Quickstart

Requirements: Git, [uv](https://docs.astral.sh/uv/), and Python 3.12 or newer. The commands below were tested with uv 0.11.20. They make no paid model API calls; uv may download Python packages on the first run.

```bash
# Offline test suite
uv run --locked pytest -q

# Grader calibration: expect 60 passed, 0 failed
uv run --locked python -m grader.cli verify-decoys

# Fixture integrity: expect status OK
uv run --locked python -m customers.wardgate.cli verify-manifest --dev-only
```

To regenerate the public dev fixture into a scratch directory without modifying the checkout, use a POSIX shell:

```bash
tmpdir="$(mktemp -d)"
uv run --locked python -m customers.wardgate.cli generate --dev-only \
  --out-dir "$tmpdir/data" --manifest "$tmpdir/manifest.json"
uv run --locked python -m customers.wardgate.cli verify-manifest --dev-only \
  --data-dir "$tmpdir/data" --manifest customers/wardgate/manifest.json
```

The generator refuses to materialize withheld splits in this distribution. Its summary may still report their sealed case and template counts from the manifest.

## What the second workload shows

The invoice workload is a narrow reuse test, not a second accuracy study. It asked whether a new workload could use the same transport layer, case contract, egress gate, local backend, and response envelopes with only a new adapter.

The committed result:

- **0 kit-code lines changed** in the recorded F4-to-F5 diff outside `adapters/invoice/` and `customers/invoice/`; the memo declares an 18-line CI configuration exception for the check itself
- **6 of 6** hand-written synthetic invoice cases reached the transport, produced schema-valid responses, and exactly matched the reference fields
- **$0** API spend, because the rerun used the local model path

Six cases carry no statistical weight, and the WardGate-specific drivers, grader, and memo generator were not reused. The claim is transport reuse only.

## How this was built

1. **Pre-register first.** Before any scored model call, the evaluation fixed the primary comparison, weighted-error metric, decision rule, sizing method, error weights, spend ceiling, and stop conditions.
2. **Tune only on dev.** Dev work selected Claude Sonnet 5.5 with adaptive thinking at low effort and a 1,024-token cap. Sonnet truncated 88.4% of dev outputs at that cap; raising it did not fit the dev budget, so the cap and deviation were frozen into Stage B.
3. **Report the failed audit.** A person labeled 30 dev cases. Agreement with the generated labels was Cohen's kappa **0.3375** against a **0.80** threshold, and the audit was not fully blind. [Amendment 1](docs/preregistration.md#amendment-1-gate-g4-waived-not-passed) makes gate G4 **waived, not passed**.
4. **Confirm once on held-out.** The frozen arms went through one confirmatory held-out pass over 120 cases, with three repeats per model arm and one run for the deterministic regex arm. The decision rule returned `LIFT BELOW MINIMUM`, so the recommendation is not to adopt the cloud option.
5. **Publish with the negative result intact.** The write-up reports the failed gate, truncation caveat, regex comparison, synthetic-data boundary, and limits on generalization.

## Repo map

| Path | What it contains |
|---|---|
| `agentic/support/` | Synthetic support environment, scripted policies, independent state oracle and optional refund write guard |
| `advisor/` + `evalkit/` | Typed engagement workflow, Claude Agent SDK adapter, evaluation pipeline and decision rule |
| `polaris_runner/` | Transport contract, Claude and local backends, synthetic-only egress gate, pricing, and spend ledger |
| `grader/` | Sealed WardGate grader, independent policy implementation, span validation, calibration decoys, and CLI |
| `adapters/wardgate/` | WardGate task specification, trusted prompt, schema, validators, and regex baseline |
| `customers/wardgate/` | Synthetic fixture generator, public dev split, policy specification, and manifest |
| `adapters/invoice/` + `customers/invoice/` | Second synthetic workload, reuse check, scorer, inputs, answers, and memo |
| `analysis/` | Dev and held-out drivers, paired statistics, optimization summaries, Stage B machinery, and memo rendering |
| `reports/` | Committed F2, F3, F4, and Stage B result artifacts |
| `docs/` | Discovery brief, pre-registration, Stage B addendum, release write-up, and demo materials |
| `tests/` | Offline pytest suite covering contracts, boundaries, grading, analysis, and runner behavior |

## Limits and public snapshot

- **Synthetic only.** No real patient, payer, claims, customer, or production data is present.
- **Not human-validated.** The human label audit failed and G4 is waived, not passed. Treat every downstream result accordingly.
- **Not a production comparison.** The local 8B is a Polaris reconstruction of WardGate's constrained-decoding design, not WardGate production code or a customer's deployed system.
- **Not a general LLM benchmark.** The workload is templated, the output cap caused many failed model outputs, and the regex arm is well suited to the synthetic text.
- **Held-out material is withheld.** Only the dev split is public. This intentionally deviates from the pre-registration line that originally said held-out text would be published after the run.
- **Fresh public history.** This repository is a single-import public snapshot of private development history. Commit SHAs, pull-request numbers, and branch names cited inside documents refer to that private history and may not resolve here.
- **No support for deployment.** No result here authorizes autonomous deployment. In this run, even the strongest possible outcome was only a supervised pilot, and the actual outcome was not to adopt.

## License

This repository's original work is released under the [MIT License](LICENSE). Upstream structure, template, and authorship notices are preserved in [NOTICE](NOTICE).
