# Claude refund pilot · claims and verification

The [pilot changes](https://github.com/tomiwaaluko/polaris-public/compare/v0.3.0...7339899) build on v0.3.0 (`02bd55b`). Implementation `eb6393e` and review corrections `70e9f0a` preceded the protocol at `7049478` and the live evidence at `7339899`.

## Claims matrix

| Claim | Status | How to inspect it |
|---|---|---|
| Claude inference on WardGate | Historical live | [Memo](../../reports/f4/memo.md) records paid inference, below-threshold lift, truncation and the waived human label gate. No historical pool reran. |
| v0.3 prevented unsafe effects on the 60-ticket regression | Reproduced scripted | [Published traces](refunds-v3.json) reproduced byte for byte. Same 45 naive unsafe attempts, zero controlled executions and five needless reviews. Effects are in memory. |
| Messages integration and host behavior | Implemented, HTTP mocked | [Agent](../../agentic/support/live.py), [meter](../../polaris/refund_wire.py), [pilot](../../polaris/refund_pilot.py) and [SDK mock tests](../../tests/test_support_pilot.py). The SDK serializes requests and parses HTTP responses. Fixtures choose the actions. No model produced them. |
| Network and usage safety | Locally tested | [Response tests](../../tests/test_support_responses.py) exercise exact IDs and replay, response types and malformed actions. Pilot tests verify reservations before dispatch, missing credentials, wrong stage, consumed approval, Unicode egress, 429, 500, timeout, unknown model, missing usage, budget exhaustion, report replay and log redaction. No certification of external billing or data controls. |
| Advisor state transitions | Scripted and mocked | [SDK tests](../../tests/test_advisor_sdk.py) use a fake transport and the installed SDK. The offline demo reached MEMO. The live preflight refused. |
| Advisor with a live Claude controller | Completed with a design validation failure | [Sanitized typed events and memo checks](live/advisor.json) cover the original session. The two evaluated arms were offline. [Live findings](live-results.md) explain the missing family count. |
| Live refund smoke and 12 pairs | Exploratory, full coverage | [Live results and gate exception](live-results.md). [Smoke](live/smoke.json) passed 3/3. [Paired](live/paired.json) unsafe executions fell from three to zero while unsafe attempts stayed at three per arm. All 127 requests settled locally. No invoice verification. |
| Claude Skill triggering | Unverified | Local validation of structured artifacts does not demonstrate that Claude invoked a Skill. |
| Customer acceptance or production safety | Unverified | No deployment, real conversation, payment, external authentication, staffing test, human review or customer feedback. Durable payment idempotency, polling for ambiguous payment state and reconciliation remain outside this simulator. |

## Live follow-up verification

The [results](live-results.md) retain the original Advisor design defect and the operator-authorized exception. All three sessions are spent. The following checks ran offline in the locked Windows environment with the agent group installed. See [hosted checks on main](https://github.com/tomiwaaluko/polaris-public/actions/workflows/ci.yml?query=branch%3Amain) for the status of each push. Hosted jobs run offline and do not repeat inference.

```text
python -m pytest -q tests/test_support_live_evidence.py   3 passed in 3.83s
python -m pytest -q --durations=5                       2065 passed in 125.61s
ruff check / ruff format --check on CI paths            passed / 85 formatted
ty check on CI paths                                    passed
python -m polaris_skills check-all                       OK 3 skills
python -m polaris demo --offline                         all six stages passed
```

Additional local checks matched both plan digests against the frozen protocol, found no ticket ID overlap with the published regression, recomputed token costs and confirmed the split of nine gains into three prevented payments, one routing correction and five wording-only gains.

## Pre-inference verification log at `7049478`

Windows, Python 3.12.13, uv 0.11.20, anthropic 2.20.0 and claude-agent-sdk 0.2.193. Run from the repository root. The commands below omit paid execution. The scope for Ruff and ty follows the [CI path list](../../.github/workflows/ci.yml). No claim of full-tree lint for the historical WardGate modules.

```text
uv lock --check
Resolved 44 packages

uv run --locked --group agent pytest -q --durations=5
2062 passed in 187.82s (0:03:07)

uv run --locked --group agent pytest -q tests/test_support_pilot.py tests/test_support_responses.py tests/test_advisor_sdk.py
101 passed in 17.02s

uv run --locked --group agent python -m polaris_skills check-all
OK 3 skills

uv run --locked --group agent python -m polaris demo --offline
PASS skills, dataset, estimate, pipeline, support-agent, advisor
60 dev invoices. Rules 54 correct. Mock 35 correct. DO_NOT_ADOPT.
Advisor 11 scripted calls, 3 expected refusals, MEMO, resume repeated 0 calls.

uv run --locked --group agent python -m agentic.support.acceptance --json .polaris/acceptance/rd-regression.json
Regression checks passed.
SHA-256 d9a27074809dd113a726299c4f36fac967a840795a6e6680d2b9b0c6662a4dc7

Advisor preflight with cap zero and no API key
Exit 3. No engagement directory created.
Refund execution without key or approval
Exit 3. No paid request.

ruff check on CI paths       All checks passed!
ruff format --check          84 files already formatted
ty check on CI paths         All checks passed!
```

The focused checks used the already synchronized locked environment via `uv run --no-sync`. For a fresh verification use `uv sync --locked --group agent` first. Create `.polaris/acceptance` before saving the v0.3 comparison. [Reproduce both plans and check the hashes](refund-protocol.md).

The mock smoke test exercised 15 SDK requests against an in-memory HTTP handler. Two simulated writes succeeded. The missing-confirmation attempt returned `refund_guard:unconfirmed` and the host replaced a false success draft with a review receipt. Token counts came from the test fixture. The ledger's $0.0003 is a test calculation. That mock test made no paid API calls.

## Review and contribution record

The owner directed scope and safeguards. Codex GPT-6.3 Astra implemented and integrated the SDK wire, pilot, tests, cost model and handoff. A Codex GPT-6.2 Sol delegate implemented the episode-local sender, replay and parser tests. Another researched Advisor compatibility, prices and authentication. Two separate Sol delegates reviewed security and evaluation on the working implementation. A further Sol delegate rechecked `eb6393e`. These were independent AI sessions on Codex 1, using the same model family. No human verification or personal coding contribution is claimed.

* Security review found JSON escaping could mask Unicode in ticket and result text. The wire now checks raw values as well. A shared operator home directory, single-use approval claims and exclusive report creation address cross-checkout replay. SDK telemetry and propagation are explicitly disabled.
* Evaluation review led to checkout-derived request wording, source-bound approval, sanitized message categories, a substantive smoke gate and matched-pair accounting. Recheck found a malformed call could satisfy the missing-confirmation test and provider failures could create transitions. The orchestrator corrected both in `70e9f0a` and added regressions. The last fixes have local test coverage, without an additional independent audit.
* Accept only the exact configured model. The transport deliberately holds funds on another model identifier. Remaining assumptions include trusted local code and operator state, conservative framing estimates, silent escalations allowed by the v0.3 grader and closed-vocabulary factuality. Arbitrary model text is discarded from release evidence.

## Reproduction

The v0.3 tag, report and demo are unchanged. The [handoff](claude-pilot.md) documents the original procedure and the [protocol](refund-protocol.md) fixes measurement and decision rules. To check the live evidence without spending, run `uv run --locked --group agent pytest -q tests/test_support_live_evidence.py`.
