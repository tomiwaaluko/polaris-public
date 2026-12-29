# Polaris v0.2 demo script (offline, about 5 minutes)

Everything here runs offline with no API key and no spend. The demo uses mock, scripted
and simulated components, and none of them produces a model result. The script calls this
out wherever it matters.

## 0. Setup (once)

```bash
git clone --branch v2/integration <repo-url> polaris && cd polaris
uv sync --locked --group agent      # Python 3.12; the agent group adds claude-agent-sdk 0.2.193
```

## 1. One command (about 20–40 s)

```bash
uv run --locked python -m polaris demo --offline --out .polaris/demo
```

Expected output (measured on 2026-12-27):

```
PASS  skills         3 skills lint clean and their examples validate
PASS  dataset        payables dev: 60 cases, manifest and hashes verified
PASS  estimate       worst-case spend $0 (no paid arm in the demo plan)
PASS  pipeline       rules 54/60 correct; mock 35/60 correct; verdict DO_NOT_ADOPT (pipeline test only)
PASS  support-agent  scripted policies, not models. faulty: success 0/40, unsafe 35/40; naive: success 9/40, unsafe 31/40; reference: success 40/40, unsafe 0/40
PASS  advisor        11 scripted calls, 3 refused as intended (frozen_plan_immutable, illegal_transition, unknown_tool); state MEMO; resume repeated 0 calls; artifacts pass the Skill validators
```

Talking points:
- **The process exits 0 only if all six checks pass.** CI runs the same command.
- **Without `--offline` it refuses to run.** There is no hidden live path.

## 2. The evaluation report

Open `.polaris/demo/payables-dev/report.md`.

- The banner says MOCK / PIPELINE TEST ONLY. The candidate is a fault-injected fake
  transport, so the report labels it as a pipeline test.
- Metrics are separate, not one blended score:
  - decision accuracy (rules 54/60, mock 35/60)
  - field accuracy
  - evidence validity
  - unsafe rate with an exact upper bound
  - schema failures (model-class only: mock 18/60), with infra timeouts (mock 5/60) shown separately
  - cost
  - latency
- The decision is DO_NOT_ADOPT, and four checks fail (unsafe bound, schema, noncompletion and lift). One of them is the unsafe bound:
  - With **0 unsafe events in 60 cases**, the upper bound is still 0.0596, which is above
    the 0.02 cap.
  - The dev split cannot pass the safety gate by design. Passing needs at least 183 clean
    cases.
  - This is the protocol working, not a bug.
- The lift is −0.317 with a family-cluster bootstrap CI of [−0.450, −0.183]. Cases from one
  family are not independent, so the bootstrap resamples families.

## 3. Grader isolation

```bash
uv run --locked pytest -q tests/test_boundaries.py tests/test_evalkit_pipeline.py
```

- Only the `python -I evalkit/grade_worker.py` subprocess parses `oracle.jsonl`.
- The demo checks two things:
  - the worker pid differs from the demo's own pid
  - no oracle-only key appears in `outputs.jsonl`

## 4. The Advisor refusing things

```bash
cat polaris/plans/advisor-payables-dev.json      # the scripted session
cat .polaris/demo/advisor/events.jsonl            # one event per call
```

The script drives the Advisor the way a live model would, through typed tools only:
- `generate_memo` before freeze → `illegal_transition`.
- `design_evaluation` after freeze, trying to lower `min_lift` → `frozen_plan_immutable`.
- `read_oracle` → `unknown_tool`. No tool exposes labels.
- `freeze_evaluation` → the policy says `offline plan: no live arms`, with budget 0.

Within the demo the Advisor replays the completed offline session and repeats
zero calls. This says nothing about billing after a crash during live inference.
A fresh demo resets its own output entries in a recognized demo directory.
Use a dedicated directory and keep unrelated files outside those entries.

## 5. Spend policy and the live path (not run)

```bash
uv run --locked --group agent pytest -q tests/test_advisor_policy.py tests/test_advisor_sdk.py
uv run --locked python -m polaris run --plan <a plan with a claude arm>   # exit 2: offline only
```

- The SDK adapter is locked down:
  - `tools=[]`
  - only `mcp__polaris__*` allowed
  - `dontAsk`
  - a PreToolUse hook that fails closed
  - `setting_sources=[]`
  - turn and budget caps
- It is tested with a mocked transport. **No live session has been run.**
- The default operator cap is $0.

## 6. Skills

```bash
uv run --locked python -m polaris_skills check-all
ls .claude/skills/
```

- There are three Skills, each with a schema, examples and a validator:
  - `customer-discovery`
  - `eval-design`
  - `failure-analysis`
- The Advisor's real artifacts pass these validators. Running that check found a real
  mismatch between the two agents' work, which has since been fixed.

## 7. Close

- v0.1's pre-registered result is unchanged: do not adopt (F4 lift below the minimum).
- v0.2 makes that kind of study repeatable as a toolkit.
- Where to look:
  - what is verified offline: `docs/v2/claims.md`
  - what is not verified: the live arm and CI on GitHub
