# Pre-registration: does a second synthetic customer run through the Polaris kit with only a new adapter? (F5)

**Status: frozen by the commit that adds this file, before the F5 rerun on the F4 base.** Drafted by the agent on 2026-12-19, not reviewed by Tomiwa. It follows the section order of the main pre-registration ([`docs/preregistration.md`](../../docs/preregistration.md), section "Second customer (F5)"), which requires the second customer to get its own pre-registration built from that template. Sections that do not apply say so.

- **Id:** `prereg-2026-12-19-invoice-reuse-v2`. Version 1 is [`preregistration.md`](preregistration.md) in this folder (9 lines, frozen before the first attempt). It stays unchanged.
- **Predicted outcome:** TODO (Tomiwa).

## What is known before this run

- A first attempt ran before F4 existed, on pre-merge runner code: 6 of 6 schema-valid exact matches with the local 8B. Its record is `result.json` as committed in this folder before this file. That number is known while writing this file. This run replaces it as the F5 record and does not change any rule because of it.
- On the F4 base (`main` at merge commit `0cf9a22`), the first attempt's driver, `customers/invoice/attempt.py`, fails the kit's own test `tests/test_boundaries.py::test_customers_generator_imports_nothing_from_grader_adapters_or_runner`: files under `customers/` may not import `adapters`. This run therefore splits the driver into `adapters/invoice/run.py` (transport only, never reads the answers) and `customers/invoice/score.py` (grades against the answers, imports no kit code). Both stay inside the allowed folders.
- The repository has no F4 tag. The F4 base is the merge commit of PR 5, `0cf9a22e1fad71238babddb1afe291f6bf908239`, recorded in `reuse_exceptions.json`.

## Promise

> Can a second, unrelated synthetic customer (invoice extraction) run through the Polaris kit with changes only in its own adapter and customer folders, relative to the F4 base?

## What a result can and cannot support

- **It can support:** a statement that the kit's transport layer (`polaris_runner`: case contract, egress gate, local backend, envelopes) served a second workload with N changed lines outside the two customer folders.
- **It cannot support:** that the kit generalizes to real customers (both customers are synthetic and self-authored); anything about model quality on invoices (6 hand-written cases, one local arm, no statistics); that the WardGate-specific drivers (`analysis/run_dev.py`, `analysis/run_heldout.py`), grader or memo generator are reusable, because this run does not use them.

## Variables

| Kind | Name | Definition |
|---|---|---|
| Lever | Customer | Invoice extraction, through `adapters/invoice/` and `customers/invoice/` |
| Outcome (primary) | Reuse check | Pass if every path changed between the F4 base and the F5 head is inside `adapters/invoice/` or `customers/invoice/`, or is a declared exception in `reuse_exceptions.json` |
| Outcome (reported) | Lines outside the customer folders | Added plus deleted lines (`git diff --numstat`) in declared exceptions, and separately in kit code (`.py` outside the two folders) |
| Outcome (reported) | Attempt | Cases reaching the transport, schema-valid responses, exact matches on reference, currency and payable total in minor units |
| Controls | Pinned | Inputs and answers SHA-256 (CRLF normalized), local model `qwen3:8b-q4_K_M` with seed 42 through the local Ollama compose setup, harness commit |

## Arms and baseline

- One arm: the local 8B through `polaris_runner.LocalOllamaBackend`, the same backend F2 and F4 used. No Claude arm runs, so there is no API spend. No baseline comparison is made.

## Data

- The 6 hand-authored synthetic invoice cases already committed in `inputs.jsonl`, with answers in `oracle.jsonl`. They were written by the agent (Codex) for the first attempt. Answers never enter a model request: the driver reads only `inputs.jsonl`.
- There is no held-out split for this customer.

## Success criteria and decision rule

- **The F5 claim holds as "reuse with no kit-code change"** if the reuse check passes and kit code lines changed is 0.
- **If any kit-code path changes**, the claim becomes "reuse with N changed lines in the core", and the memo lists each path and its count.
- **A declared exception that is not kit code** (the CI job that runs the check) is reported with its line count. It does not count as a core change.
- The attempt counts are reported as they come. No count threshold is set, because 6 cases cannot support one.

## Failure accounting

- A case whose transport returns a failure is reported with its failure type. It is not retried, apart from the backend's own handling.
- If the local service is unavailable, the attempt is reported as not run, and the reuse check still runs.

## Spend

- 0 USD. No paid call is allowed in F5.

## Deviations

Any deviation is written in the F5 memo (`customers/invoice/memo.md`) and the build log.
