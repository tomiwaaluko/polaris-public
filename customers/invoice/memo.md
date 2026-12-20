# F5 engagement memo: second synthetic customer (invoice extraction)

> Drafted by the agent on 2026-12-19, not reviewed by Tomiwa. All data is synthetic and self-authored.

**Answer.** The second customer ran through the Polaris kit's transport layer with **no change to kit code**: 0 kit-code lines changed relative to the F4 base. The only path outside the two customer folders is the CI job that runs the reuse check (`.github/workflows/ci.yml`, 18 lines). This is reuse of the transport layer only. The WardGate drivers, grader and memo generator were not reused.

| Item | Value |
|---|---|
| Pre-registration | [`preregistration-v2.md`](preregistration-v2.md), id `prereg-2026-12-19-invoice-reuse-v2`, frozen in `5f5af2c` before the rerun. Version 1: [`preregistration.md`](preregistration.md) |
| F4 base | `0cf9a22e1fad71238babddb1afe291f6bf908239` (merge commit of PR 5; no F4 tag exists) |
| Reuse check | `customers/invoice/reuse_check.py`, configuration [`reuse_exceptions.json`](reuse_exceptions.json); CI job `f5-reuse` on `f5/` pull requests |
| Attempt record | [`result.json`](result.json), harness commit `5f5af2c` |
| API spend | 0 USD |

## Reuse check

Fixed range from the F4 base to the F5 head, from `git diff --numstat`:

| Category | Result |
|---|---|
| Paths inside `adapters/invoice/` and `customers/invoice/` | all F5 files (adapter, driver, scorer, check, fixture, pre-registrations, result, this memo, tests) |
| Declared exceptions | `.github/workflows/ci.yml`: 18 lines, the CI job that runs this check. Configuration, not kit code |
| Kit-code lines changed (`.py` outside the two folders) | 0 |
| Undeclared paths | none |
| Outcome | **passed** |

By the main pre-registration's rule, the claim is "a second customer runs through the same kit with only a new adapter", limited to the transport layer, with one CI configuration file added to enforce the check.

## Attempt on the F4 base

The invoice driver (`adapters/invoice/run.py`) builds an `EngagementSpec` and calls `LocalOllamaBackend.run_case` for each case. These are the same kit transport calls that the WardGate dev and held-out drivers make. The kit's egress gate applies, and the driver never reads the answers. The scorer (`customers/invoice/score.py`) compares each response with the hand-written answer.

| Measure | Value |
|---|---|
| Arm | local `qwen3:8b-q4_K_M`, seed 42, through the local Ollama compose setup |
| Cases | 6 |
| Reached the transport without failure | 6 |
| Schema-valid responses | 6 |
| Exact matches (reference, currency, payable total in minor units) | 6 |
| Inputs / answers SHA-256 | `4f96a690...` / `21d63181...` (unchanged from the first attempt) |

## What changed since the first attempt

- The first attempt (before F4 existed, on pre-merge runner code) also scored 6 of 6. On the F4 base its driver, `customers/invoice/attempt.py`, failed the kit's own boundary test: files under `customers/` may not import `adapters`. Only the reuse check against the merged kit surfaced this.
- The driver was split, inside the allowed folders. The adapter side runs the cases and the customer side scores them. No kit file or test was changed to accommodate it.

## What this can and cannot support

- **Supports:** the kit's transport layer (case contract, egress gate, local backend, envelopes) served a second, unrelated workload with no kit-code change.
- **Does not support:** that the kit generalizes to real customers, because both customers are synthetic and written within this project. It also does not support anything about model quality on invoices: 6 hand-written cases and one local arm carry no statistical weight. Nor does it show that `analysis/run_dev.py`, `analysis/run_heldout.py`, the grader or the memo generator are reusable. They are WardGate-specific, and reusing them would need core changes that this check would count.

## Deviations and limits

- **No F4 tag.** The main pre-registration names `<F4 tag>..<F5 tag>`. The F4 base is the PR 5 merge commit, and the CI job checks the PR head commit. Creating `f4` and `f5` tags at the merge commits is left to the project owner.
- **The v2 pre-registration was written after the first attempt's 6 of 6 was known.** It sets no count threshold, so that knowledge could not move a cutoff. Version 1 (9 lines) did not follow the template; it stays as it was.
- **The 6 cases were written by an agent (Codex)** for the first attempt. A local model, not Claude, answered them.
- **The CI job runs only on `f5/` pull requests**, so later milestones do not fail a check that applies to the F4..F5 range only.

## Next steps

- Tomiwa: review this memo and both pre-registrations; give the predicted outcome (TODO (Tomiwa)).
- Optional: tag `f4` at `0cf9a22` and `f5` at the F5 merge commit, so the check can name the tags the main pre-registration uses.
