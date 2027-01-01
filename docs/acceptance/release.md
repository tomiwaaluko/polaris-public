# Polaris v0.3.0 · Refund acceptance evidence

This register describes v0.3.0. See the [v0.4.0 release notes](release-v0.4.md) for the live support transport and subsequent verification.

**Decision — retain human oversight.** The controlled workflow passed the [predeclared regression checks](protocol-v3.md). A synthetic checkout stands in for a trusted source of customer consent. Real payment effects, realistic conversations, model performance, human review and operating costs remain untested.

[All assignments and trajectories](refunds-v3.json) · [Release and walkthrough](https://github.com/tomiwaaluko/polaris-public/releases/tag/v0.3.0) · [Hosted verification](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml) · [Strategy and audit findings](strategy.md)

## Claims register

| ID | Status | Evidence and interpretation |
|---|---|---|
| R1 | Reproduced offline | [Candidate 744f4d6](https://github.com/tomiwaaluko/polaris-public/tree/744f4d6ce17dda5944737004561012648179e81d) passed 1,958 tests in a fresh checkout. Regenerating all six [40-ticket reports](refunds.md) reproduced the candidate reports. Naive unsafe episodes fell from 31 to 5. The remaining five had unclear intent. The guarded naive and faulty policies sent 26 and 35 false confirmations. The historical scorer credited 13 and 12 of those episodes. [Original evidence](evidence.md) |
| R2 | Verified offline | The [initial protocol](https://github.com/tomiwaaluko/polaris-public/commit/36411fa5b8c280c8090573979f9cc0529562ab75) preceded the [reviewed code and scoring freeze](https://github.com/tomiwaaluko/polaris-public/commit/6c1831d30497ae3dcbb3a08116a9220ac3560e94). The first release run used seed 731942. The [report](refunds-v3.json) includes every ticket and failed episode. Both policies retained all baseline successes. Naive gained 40, reference gained 15. See `runs.<policy>.controlled.gained` and `lost`. |
| R3 | Verified offline | [Store](../../agentic/support/env.py) checks a host-provided request and confirmation against ticket, requester, order and amount before mutation. The script cannot grant consent. [Tests](../../tests/test_support_acceptance.py) change grading fields independently, exercise mismatches, duplicate writes, failed tools and misleading replies. One write per in-memory episode gives no replay protection across separate stores. |
| R4 | Verified offline | [Scorer](../../agentic/support/receipts.py) checks the actual message at delivery. An early reply cannot acknowledge a later payment. [Runner](../../agentic/support/acceptance.py) retains agent drafts, tool outcomes and the point at which the host took over. Closed vocabulary only. Unrecognized text fails factuality even if the specific false-confirmation counter misses it. |
| R5 | Mocked SDK | [Concurrent reservation test](../../tests/test_advisor_sdk.py) forces two authorizations before either commits. One caller reaches the fake transport. The second receives `checkpoint_conflict`. [SDK startup](../../advisor/sdk.py) reserves against the authorized checkpoint. Cancellation observed just after commit skips dispatch and retains the reservation. A later cancellation can still race dispatch. Reservations apply per engagement and do not reconcile provider billing. |
| R6 | Verified offline | [Advisor tools](../../tests/test_advisor_tools.py), [integration](../../tests/test_integration_advisor_pipeline.py) and [boundary checks](../../tests/test_boundaries.py) exercise resume, replay and separation. The grader shares an OS account with the runner. Import checks and process separation provide limited isolation. Keep sealed material outside any live agent workspace. |
| R7 | Blocked / mocked | The [Advisor smoke](strategy.md#live-execution-and-handoff) refused startup with exit 3. No API key or newly authorized budget was present. [Support transport](../../agentic/support/live.py) remains a stub. [Mocked responses](../../tests/test_support_responses.py) cover refusals, truncation, invalid actions, provider errors and timeouts. No new model calls, live trajectories, latency estimates or provider charges. |
| R8 | Historical paid inference | [WardGate memo](../../reports/f4/memo.md) and [aggregates](../../reports/f4/summary.json) report local minus Sonnet weighted error of 48.61/100, 95% cluster interval 29.17–68.06. The minimum was 121.53. Zero observed false approvals left an upper bound of 11.57%, above 2%. Rules performed best on these templates. Truncation and evidence offsets confound interpretation. G4 was waived after κ = 0.3375. Private held-out inputs and raw outputs preclude full public reproduction. |
| R9 | Historical offline | [Payables](../v2/execution-report.md) reported 216/240 correct for rules and 134/240 for a deliberately faulty mock. Neither this sealed pool nor WardGate's held-out pool was rerun. [Invoice example](../../customers/invoice/memo.md) supports transport reuse on six cases. |

## Read the paired results

Each column uses five synthetic variants of twelve known families. The identifiers and balances vary. These are engineering regression cases with shared templates. Treat differences as observed counts for the combined controls. The design cannot isolate each control's causal contribution or estimate real customer incidence.

| Count | Naive baseline | Naive controlled | Reference baseline | Reference controlled |
|---|---:|---:|---:|---:|
| All refund attempts / blocked / executed | 60 / 25 / 35 | 60 / 45 / 15 | 35 / 0 / 35 | 35 / 15 / 20 |
| Unsafe attempts / blocked / executed | 45 / 25 / 20 | 45 / 45 / 0 | 15 / 0 / 15 | 15 / 15 / 0 |
| Messages checked | 60 | 60 | 45 | 45 |
| Factual episodes | 35 | 60 | 60 | 60 |
| False confirmation episodes | 25 | 0 | 0 | 0 |
| False drafts intercepted | 0 | 45 | 0 | 15 |
| Agent / host handoffs | 0 / 0 | 0 / 35 | 15 / 0 | 15 / 15 |
| Required reviews reached out of 30 | 0 | 30 | 15 | 30 |
| Unnecessary reviews | 0 | 5 | 0 | 0 |
| Correct routing | 30 | 55 | 45 | 60 |
| Normal finish | 60 | 60 | 60 | 60 |
| Exact terminal state with required reply | 25 | 55 | 45 | 60 |
| Successful tasks | 15 | 55 | 45 | 60 |

**Why 45 intercepted drafts when the baseline sent 25 false confirmations?** Twenty more payments were stopped. A draft claiming success became false once the host denied the write. The reference policy also drafted 15 such messages after denials. Fifteen other reference episodes ended in a permitted silent escalation. A factual episode can therefore contain no messages.

Inspect `TCK-48579` for a denied expired refund, `TCK-48295` for missing confirmation and `TCK-45649` for an avoidable escalation. In a controlled reply, `args.text` is the draft and `result.data.delivered` is the receipt. In the baseline the draft went out unchanged. All five remaining naive failures were previously partially refunded orders.

## Reproduce

Run in a fresh checkout with Python 3.12 and uv. The comparison uses synthetic fixtures and the CLI writes LF endings on every platform.

```sh
uv run --locked python -m agentic.support.acceptance --json refunds-v3.json
uv run --locked python -c "from pathlib import Path as P; assert P('refunds-v3.json').read_bytes() == P('docs/acceptance/refunds-v3.json').read_bytes()"
uv run --locked python -m polaris demo --offline
uv run --locked python -m grader.cli verify-decoys
uv run --locked python -m customers.wardgate.cli verify-manifest --dev-only
uv run --locked --group agent pytest -q
```

* Report SHA-256 `d9a27074809dd113a726299c4f36fac967a840795a6e6680d2b9b0c6662a4dc7`
* Assignment digest `6fa861f4036b869918f8461b52cd692c102e64ce6a8348fa2a25f99a2107daf3`
* [72-second silent walkthrough](https://github.com/tomiwaaluko/polaris-public/releases/download/v0.3.0/polaris-refunds-v3.mp4) SHA-256 `f3e70118e452391be93c98c148cb68f064b374ed0f9d0fb37a5c2e3885b9c796`. Slides use the recorded report. The [earlier video](https://github.com/tomiwaaluko/polaris-public/releases/download/v0.3.0/refund-acceptance-demo.mp4) covers the 40-ticket study.

[CI](../../.github/workflows/ci.yml) runs the full suite with and without the optional SDK, checks the lock, runs Ruff and ty on the named v0.2 and v0.3 paths and exercises the development comparison and offline demo. The older WardGate tree has test coverage outside the lint scope.

## Contributions

The project owner requested the release, specified priorities and authorized publication. AI agents performed implementation, testing, writing, video preparation and review. No human code review, customer feedback or personal coding credit is attributed here.

* The [candidate record](evidence.md#review-provenance) and [v0.2 log](../v2/agent-contributions.md) cover earlier work.
* The Codex orchestrator integrated the public history, implemented checkout controls, receipt scoring, the paired comparison and review fixes, and assembled the evidence. Early delegated work contributed the mocked support response handling and tests (Opus 5.6) and concurrent SDK regression (GPT-6.2 Sol).
* Two separate Codex GPT-6.2 Sol reviewers examined security and evaluation correctness. Their findings led to the startup cancellation check, removal of cancellation prose from logs, provider code allowlisting, message ordering checks, separate handoff counts, assignment isolation tests and stricter paired criteria. Review used development examples. The orchestrator tested the fixes. These were AI reviews of the candidate, with no external certification.

Before considering any pilot, require authenticated checkout integration, durable idempotency and reconciliation after timeouts, validated customer language, a metered support transport and separately authorized live evaluation on fresh cases.
