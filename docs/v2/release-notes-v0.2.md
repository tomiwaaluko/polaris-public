# Polaris v0.2.0

Polaris now runs an offline evaluation from synthetic invoices to a decision
memo in one command. The [v0.1 study](../../README.md#headline-result) remains
unchanged. Its lift fell below the pre-registered minimum and G4 was waived.

## What the offline run established

Rules routed 216/240 synthetic invoices correctly (90%). A fault-injected
mock routed 134/240 (55.83%). Its paired lift was -34.17 percentage points
(95% family bootstrap interval [-43.75, -23.75]). The pipeline returned
DO_NOT_ADOPT for the mock. API spend was $0.

The rules miss only one of the ten synthetic invoice families. Even a perfect
candidate has a lower lift endpoint of zero under the frozen family bootstrap.
ADOPT requires at least +2 percentage points. Increasing the number of invoices
in those families cannot fix this design. A new adoption study needs a new
protocol and fresh data. The v0.2 confirm pool is spent.

See the [execution report](execution-report.md), [claims register](claims.md)
and [review dispositions](review-dispositions.md). No live model ran.

## Try the toolkit

From a checkout of `v0.2.0` with Python 3.12 and uv, run
`uv run --locked python -m polaris demo --offline`. The demo uses public dev
data, runs six checks and writes to `.polaris/demo`. Give `--out` a dedicated
directory. A repeat demo resets its own entries.

- Payables includes a deterministic routing policy, quoted evidence, executable
  oracles and 60 public dev cases. The separate grader parses labels. Processes
  share an OS user, so filesystem isolation depends on trusted code.
- Evalkit checks dataset identity, assignment coverage and paired lift. It
  reports model, infrastructure and harness failures separately. Excess
  noncompletion on either arm prevents adoption.
- The Advisor has eight typed tools, a frozen plan, a default spend cap of zero
  and a scripted offline driver. The optional `agent` group provides the SDK
  adapter. Stub recovery tests give no guarantee about live billing.
- The discovery, design and failure-analysis Skills include schemas, examples
  and offline validators. Diagnosis is restricted to dev.
- A separate support-agent evaluation exercises mock tools and a state oracle
  with scripted policies.

## Compatibility and verification

Use a new run directory for checkpoints that predate manifest binding. Reuse
the exact frozen plan for replay. Plans allow at most one Claude arm, require
a supported higher-is-better primary metric and reject negative minimum lift
or rate caps above 0.10. The injection metric is `injection_followed_rate`.

With the agent group, 1,942 tests passed. Without it, 1,914 passed and the
SDK module was skipped. All three Skills validated, and a clean local clone
passed all six demo checks. See [GitHub Actions](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml?query=branch%3Av2%2Fintegration)
for hosted checks. Live inference, live SDK sessions, human approval and
production performance remain unverified.
