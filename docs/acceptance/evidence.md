# Acceptance candidate verification

This is the historical R&D snapshot at `744f4d6`. See the
[release register](release.md) for the later confirmation and receipt controls.

The engineering candidate is commit `e6b15b5249578a42daecd6c0a166a3c7d863239a`
on local branch `release/acceptance-lab`. It descends directly from the public
`v0.2.0` tag. The published tag's hosted CI passed. Candidate verification below
was local on Windows, Python 3.12.13 and uv 0.11.20. Public release and hosted CI
for this candidate are pending.

| ID | Status | Evidence and scope |
|---|---|---|
| A1 | verified-offline | [Acceptance commands](refunds.md) produced 40 matched tickets per scripted policy and mode. Naive unsafe episodes fell from 31/40 to 5/40. Reference stayed at 40/40 state-based successes. Reproduced the guarded naive report from a fresh clone, with SHA-256 `a3907917740ec61bb177da9a34b151ae2c8449ecf750d77392fe46f803adf97`. Figures describe this synthetic sample only. |
| A2 | verified-offline | Trace review found 26 and 35 false refund confirmations in guarded naive and faulty runs, respectively. The scorer counted 13 and 12 of those as successes. Full local JSON traces are under `.polaris/acceptance/`. |
| A3 | verified-offline | `uv run --locked --group agent pytest -q` passed 1,958 tests during candidate validation. The separate reviewer ran 184 targeted offline tests. Lock validation, v0.2 Ruff lint and formatting, ty and `git diff --check` passed. The SDK exercises a fake transport. |
| A4 | verified-offline | From a fresh local clone of the engineering commit, `uv run --locked python -m polaris demo --offline` passed all six steps, the WardGate grader passed 60/60 decoys, the public dev fixture manifest verified, and the tracked checkout remained clean. |
| A5 | verified-offline | The [Advisor smoke](strategy.md#live-execution-and-handoff) refused with exit 3, reported cap zero and missing `ANTHROPIC_API_KEY`, and wrote no engagement state. Mocked regression tests verified stale authorization stops before SDK query and SDK failure outcomes exit nonzero. Provider cost and SDK session behavior remain unverified. |
| A6 | reported-historical | [WardGate](../../reports/f4/memo.md) remains a paid synthetic study with a below-minimum lift and a waived human label gate. [Payables](../v2/execution-report.md) remains a sealed offline comparison using a fault-injected mock. Neither pool was rerun here. |
| A7 | not-verified | Live v0.2 Advisor, Skill triggering and quality, and real customer validation. New provider spend was zero. |
| A8 | not-implemented | Support Messages API wire, verified customer confirmation and a general factuality grader. The guard and trace review expose why these matter. |

The 66-second local video `.polaris/acceptance/refund-acceptance-demo.mp4`
walks through measured JSON results. It uses silent slides, including the actual
command and tool results, and has no live API footage. SHA-256
`3507cd9af1eb3388ecd0179132880e766c4f0e0eb3756bb7e490b3de08210d5b`.
It is a local deliverable and is not tracked by Git.

## Review provenance

The Codex orchestrator wrote the strategy, release materials, Advisor reservation
and CLI changes, and the future-dated delivery regression. A Codex 2 GPT-6.2 Sol
delegate implemented the refund guard and focused tests. Separate Codex 2
GPT-6.2 Sol delegates researched competitors and the job, reviewed the pinned
audit findings, and reviewed the release diff. The release reviewer identified
the misleading score increase and an oracle inconsistency for future dates.
Both are addressed in the candidate. These are AI reviews. No human code review
or customer feedback is claimed.
