# Agent contribution log (v0.2)

v0.2 was built by AI agents under an orchestrator agent. This page records who did what so
that no work is misattributed: not to the project owner, and not between models. "Owner"
means Tomiwa Aluko, who set the mission and constraints. **The owner did not review or
approve the v0.2 code or results unless a line below says so.** At the time of writing,
none does.

The `Agent-Authored-By` commit trailers were written by whoever made each commit. Some
trailers name the wrong model or harness. Where they disagree, this table is the corrected
record, and the commits are left unamended so that history is not rewritten.

| Workstream | Scope | Built by (model, harness) | Commit trailer says | Integrated by |
|---|---|---|---|---|
| Gate 0 | Baseline measurement, plan and workload contracts, ADRs 0001–0005, task DAG | Claude Opus 5.5, Claude Code (orchestrator) | same | n/a |
| A | Payables workload: generator, oracle, seal CLI, adapters, scorer, quote locator, adversarial families | GPT-6.3 Astra, Codex | branch commit: Claude Opus 5.5 in Claude Code; merge commit: GPT-6.3 Astra in Codex | orchestrator |
| D | evalkit: registry, pipeline, grade worker, metrics, decide, report | Gemini Helium, Antigravity | same | orchestrator |
| C | Skills `customer-discovery`, `eval-design`, `failure-analysis`; `polaris_skills` lint and validators | Claude Opus 5.6, Devin | branch commit: Claude Opus 5.5 in Claude Code; merge commit: Opus 5.6 in Devin | orchestrator |
| P1-B | Mock-tool support-agent eval with state oracle | Claude Opus 5.6, Devin | branch commit: Claude Opus 5.5 in Claude Code; merge commit: Opus 5.6 in Devin | orchestrator |
| B | Advisor: state machine, tools, policy, store, scripted and SDK drivers, CLI | Claude Opus 5.6, Devin | branch commit: Claude Opus 5.5 in Claude Code; merge commit: Opus 5.6 in Devin | orchestrator |
| Integration | Merge conflicts, unsafe-bound reconciliation, plan hardening, `polaris` CLI and demo, CI, Advisor-on-real-pipeline test, these docs | Claude Opus 5.5, Claude Code (orchestrator) | same | n/a |
| Review: eval correctness | Metrics, decision rule, bootstrap, oracle and workload | GPT-6.3 Astra, Codex after Fable quota limits | n/a (read-only) | integration delegate |
| Review: security and threat | Oracle isolation, freeze, spend, SDK lockdown, untrusted text | Claude Opus, report self-identifies as 5.5 after an Astra quota failure | n/a (read-only) | integration delegate |
| Simulated personas, critique and case study | Technical lead, security, business owner, critic; claims audit | GPT-6.3 Astra, Codex (`codex_2`, reasoning effort high), after a Claude Fable 5.2 attempt failed for lack of usage credits | `docs/v2/personas-and-case-study.md` (header and status table by the orchestrator) | orchestrator verified 5 findings; all confirmed; 4 fixed, 1 kept as a stated limit |

## Notes on independence

- Astra reviewed the pipeline by Gemini Helium and the payables work by Astra.
  The payables review shares its author model.
- The security review shares the Opus family with the Advisor. The launch record
  names 5.6 and the report names 5.5. The exact version is unresolved.
- The integration delegate (GPT-6.3 Astra in Codex) completed the existing
  in-progress review fixes, aligned the contracts, ran offline checks and prepared
  the freeze and evidence. See [review dispositions](review-dispositions.md).
- No review is human review. Synthetic oracles and multi-agent checks are not human
  validation.

## Model policy followed

The owner's rule: only premium frontier models (Opus, Fable, Astra, Sol, Helium), never SWE
models, and no fusion, sidekick, adaptive, auto or default routers. Every delegation named
its model explicitly.

## What the orchestrator changed after merges

These are recorded so that a reviewer can tell integration fixes apart from workstream
output:

- `e1ae141`:
  - unsafe precedence in underpowered runs (an observed unsafe rate above the cap is DO_NOT_ADOPT)
  - boundary source trees
  - the Python 3.12 pin
- `0a1b1bd`:
  - one unsafe-bound definition (one-sided 97.5% Clopper-Pearson)
  - plan validation hardened against non-finite and huge numbers
  - bootstrap default 10,000
- `a44aa8f`:
  - the Advisor requires at least one success criterion, matching the customer-discovery Skill schema; found by running the Advisor's real artifacts through C's validators
  - the `polaris` CLI, the demo and CI
