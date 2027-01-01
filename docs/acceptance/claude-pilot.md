# Claude refund pilot · R&D handoff

**Follow-up** - See [live findings and deviations](live-results.md) before using these commands. All three stages ran at commit 7049478. Use that revision to reproduce the historical plan digests offline. Current checkout plans have a new identifier and require a new prospective protocol and separate authorization before paid execution. The example brief now explicitly supplies its family count.

**Preflight at `7049478` - live execution was blocked.** The authorized environment had no `ANTHROPIC_API_KEY` and no approved live cap. No new provider calls or charges. Account entitlements, balances, real behavior, usage and latency are unknown. Do not transfer a WardGate allocation or coding subscription. Keep the [published v0.3 release](https://github.com/tomiwaaluko/polaris-public/releases/tag/v0.3.0) as the application evidence.

The [role](https://job-boards.greenhouse.io/anthropic/jobs/5446014008) lists January 3, 2027 and emphasizes working Claude integrations, technical discovery, troubleshooting and demos. Keep the focused acceptance lab. Show why a successful write can be unauthorized and why a blocked payment can still produce a misleading confirmation. A live trace would help, but submission can proceed with the historical API study and the scripted demonstration.

## Independent assessment

* The report's numerical portfolio ratings have no calibration. There was a fictional requirements brief. Customer discovery, human validation and production impact remain unverified.
* The 60-ticket comparison measures host effects on two scripts. It cannot establish how a model reacts to a tool denial. The five prior-credit failures arose when the naive script requested the original total. The new smoke includes this case. Its mocked trajectory proves the wiring can process the remaining balance. There is no basis to weaken authorization or tune a prompt on the published cases.
* The old parser recognized stop reasons but the offline renderer invented IDs. A live path must replay actual assistant blocks with their corresponding IDs. The SDK alone cannot supply a spend boundary. The [wire](../../polaris/refund_wire.py) uses the existing ledger, prices, error classifier and egress gate without forcing support messages into the extraction schema.
* A smoke should demonstrate the correct effects. An SDK terminal response alone provides insufficient evidence. The paired stage requires a successful, matching live smoke and its own approval. The model can escalate before attempting a payment. Requiring a bad write from a cautious model would reward the wrong behavior.
* The premium model proposed during research would add cost and a new allowlist entry. Haiku 5.5 is already the Advisor default, supports the required tool mode and has a tested local price table. Account access still needs to be verified under authorization. Exact-ID mismatches hold the reservation, even if another workflow would accept a dated suffix.

## Feasibility and forecast

Anthropic's [model catalog](https://platform.claude.com/docs/en/about-claude/models/overview) lists `claude-haiku-5-5`, `claude-sonnet-5-6`, `claude-opus-5-6` and `claude-fable-5-2`. Only the first is selected for this pilot. It supports [thinking disabled](https://platform.claude.com/docs/en/build-with-claude/thinking/turn-off). The [tool protocol](https://platform.claude.com/docs/en/agents-and-tools/tool-use/implement-tool-use) and [single-call setting](https://platform.claude.com/docs/en/agents-and-tools/tool-use/parallel-tool-use) and [stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons) inform the replay and fail-closed checks. The [Agent SDK](https://code.claude.com/docs/en/agent-sdk/quickstart) and [Messages SDK](https://github.com/anthropics/anthropic-sdk-python) both support a Console API key. Use a scoped key supplied by the operator through the environment in an isolated process. Avoid profile, login, proxy, instrumentation or alternate provider configuration.

[Standard prices](https://platform.claude.com/docs/en/about-claude/pricing) in USD per million tokens at review time are $0.10 input and $0.50 output up to 100,000 input tokens **per request**. Longer prompts cost $0.50 and $2.50. Five-minute and one-hour writes cost 1.25× and 2× input. US-only routing costs 1.1×. Recheck pricing before approval. Estimates assume global standard inference, no cache discounts, no extra server tools or retries. They exclude taxes. The Advisor runs offline rules and mock arms.

| Stage | Low | Base | High | Conservative exposure |
|---|---:|---:|---:|---|
| A · one Advisor engagement | $0.006525 | $0.01205 | $0.02550 | $0.0798336 stress case below. SDK threshold can overshoot |
| B · three controlled development tickets | $0.001755 | $0.00480 | $0.029025 | $0.2204928 summed reserves |
| C · twelve pairs, one attempt per arm | $0.01404 | $0.03840 | $0.23220 | $1.7639424 summed reserves |

Recompute with turns T, initial input I (system, ticket, tools and schemas), input growth G per tool exchange and output O per turn including reasoning. Cumulative input is T×I + G×T×(T−1)/2. Output is T×O. Multiply tokens by respective rates, divide by one million and multiply by episode count. These are planning assumptions.

| Per episode | Low T/I/G/O | Base | High |
|---|---|---|---|
| Advisor | 9 / 4000 / 500 / 250 | 10 / 5500 / 900 / 500 | 12 / 8000 / 1500 / 1000 |
| Refund | 3 / 1300 / 200 / 90 | 5 / 1600 / 350 / 180 | 9 / 2500 / 1000 / 850 |

For A, allow 12 turns, 4,096 output per typical request and no operator retry. Stress 20,000 input per turn charged at one-hour write prices and US routing. This gives 1.1 × (240000 × 0.20 + 49152 × 0.50) / 1M = $0.0798336. One duplicate of the entire session doubles it. The [Agent SDK budget](https://code.claude.com/docs/en/agent-sdk/python#claudeagentoptions) is a client estimate. The [CLI controls](https://code.claude.com/docs/en/env-vars) do not prove hard bounds on internal requests, output or retries. A deliberately extreme envelope of 12 requests at 1M input and 128k output each, long-tier one-hour writes and US prices, is $17.424 before extra attempts (overcounts a shared context window). There is no defensible absolute billing ceiling from these flags alone. Use separately enforced provider limits or leave A blocked if overshoot is unacceptable.

For B/C, each send checks the full serialized request against 24,000 bytes. Reserve for 32,000 input tokens including framing, all priced as one-hour writes, plus 2,048 output and 10% geographic headroom. This is $0.0081664 per call, $0.0734976 per nine-call episode and $1.9844352 combined for B and C. No cache is requested. The byte allowance is conservative engineering headroom, not an Anthropic guarantee. An overrun records actual priced usage and stops the run. Requests time out after 30 seconds of SDK network inactivity. Nine requests bound attempts, not elapsed wall time. No automatic retries. The shared $10 ledger maximum is a code limit only. **None of these estimates grants spending authority.**

## Operator procedure

Use a clean checkout of the candidate, Python 3.12 and uv. Planning requires no credential and makes no model calls.

```powershell
uv sync --locked --group agent
uv run --locked --group agent python -m polaris.refund_pilot smoke
uv run --locked --group agent python -m polaris.refund_pilot paired
uv run --locked --group agent python -m advisor live --engagement-dir .polaris/rd-advisor --workload payables --request-file docs/acceptance/advisor-smoke.md --live-cap-usd 0
```

The last command should refuse. The remaining commands document the original opt-in procedure. A new study requires a new protocol and approval. No approval files ship. Verify the key's organization, allowlist, remaining funds, provider limits, current price table and approved stage outside the agent. Isolate dev-only inputs from any sealed data. Keep the existing Advisor tool restrictions.

### A · Advisor

Use a fresh engagement directory. Supply an operator-approved `$HOME/.polaris/advisor-smoke.toml` with a `[policy]` table containing decimal strings `live_cap_usd` and `session_budget_usd` (same amount for a single session), `model_allowlist = ["claude-haiku-5-5"]` and `credential_env = ["ANTHROPIC_API_KEY"]`. Separate allocation from B/C. The full reservation persists even on failure.

```powershell
$env:CLAUDE_CODE_MAX_RETRIES = '0'
$env:CLAUDE_CODE_MAX_OUTPUT_TOKENS = '4096'
$env:CLAUDE_CODE_DISABLE_FAST_MODE = '1'
uv run --locked --group agent python -m advisor live --config "$HOME/.polaris/advisor-smoke.toml" --engagement-dir .polaris/rd-advisor --workload payables --request-file docs/acceptance/advisor-smoke.md --model claude-haiku-5-5 --max-turns 12
uv run --locked --group agent python -m advisor status .polaris/rd-advisor
```

Inspect checkpoint, typed events, denials, frozen dev plan, terminal MEMO and memo artifact. Require an actual successful dev pipeline and validated artifacts. Reconcile usage, model, reported cost and Console billing. SDK success alone is insufficient. Stop on refusal, missing evidence or uncertainty. Human operator sequencing of A before B remains necessary because they have separate spending mechanisms.

### B and C · Refunds

Use separate externally approved TOML files. Each must contain exactly these top-level fields. Replace every placeholder outside Git. The total is fixed across stages and the ceiling is cumulative, including B spend in C. A UUID identifies one approval. A plan digest binds the stage, source, SDK, lockfile, prompts and fixtures. Stage C requires a separate review of B and a fresh authorization.

```toml
approve = true
approval_id = "<operator-issued unique UUID>"
plan_sha256 = "<plan_sha256 from this stage's offline command>"
total_usd = "<approved cumulative refund budget>"
ceiling_usd = "<approved cumulative ceiling through this stage>"
```

```powershell
uv run --locked --group agent python -m polaris.refund_pilot smoke --execute --approval "$HOME/.polaris/refund-smoke.toml"
```

Inspect the sanitized report and ledger, check actual usage and response completeness and reconcile billing before considering C. If settings change after B, this plan is invalid. Preserve the old record and register a separately reviewed experiment. Do not retry a spent stage or delete state to unlock execution.

```powershell
uv run --locked --group agent python -m polaris.refund_pilot paired --execute --approval "$HOME/.polaris/refund-paired.toml"
```

Reports, single-use UUID markers and the SQLite ledger live under `$HOME/.polaris/refund-pilot/` across checkouts. The operator controls file integrity and permissions. This is a local trust boundary, with no cryptographic approval or distributed lock across accounts or machines. The support client pins the Anthropic API endpoint and disables redirects, environment proxy inheritance, SDK telemetry and trace propagation. Unknown outcomes retain funds. Do not repeat a submission after a timeout. Preserve the ledger and last checkpoint, reconcile outstanding reservation IDs against provider evidence and use the existing ledger settlement procedure. The report checkpoints after each episode. A process crash can leave an in-progress episode partially unrecorded. No automatic resume.

See the [prospective protocol](refund-protocol.md) and [verification record](pilot-verification.md).
