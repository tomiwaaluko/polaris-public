# Polaris R&D decision record

This record describes the candidate before integration. See the
[release register](release.md) for subsequent work and verification.

## Decision

Build a customer acceptance lab around one consequential Claude workflow. Lead the
application with the already-public WardGate case study, then demonstrate the
refund lab as the next product slice. WardGate shows paid API execution, a real
configuration failure and a decision a customer could act on. The refund lab
adds stateful tools and a bounded, inspectable control. Its current demonstration
is offline.

Anthropic's January 3, 2027 posting emphasizes functional applications, API and
SDK integration, customer discovery, demos, troubleshooting and deployment
optimization, alongside Claude agents and Skills. A clear demonstration of one
engineering decision is more informative than a feature inventory. The candidate
can explain the decisions they made and the results they checked. The synthetic
brief and agent work provide no customer or personal coding credit on their own.
[Job description](https://job-boards.greenhouse.io/anthropic/jobs/5446014008)
· [Candidate AI guidance](https://www.anthropic.com/candidate-ai-guidance)

| Direction | Differentiation and customer utility | Functionality, depth and feasibility |
|---|---|---|
| General evaluation toolkit | Useful infrastructure in a market with versioned datasets, immutable runs, traces, assertions and CI already available | Maturest local code. Shows eval design, with limited evidence of building a working Claude solution |
| Support acceptance lab | Reusable customer artifact when it links a concrete policy and independently observed state to a pilot decision. A refund simulator alone has substantial precedent | Existing five tools, oracle and scripted controls support a complete offline workflow. Live support transport and truthful replies remain gaps |
| Autonomous solutions architect | Broader coverage of discovery and implementation, with direct competition in realistic agent construction and release workflows | Open-ended generation and runtime permissions increase evaluation and operational burden. Weak prospect for a complete release by January 3 |
| WardGate-led portfolio plus bounded acceptance lab | The public API study supplies credible history today. A non-clinical tool workflow shows how the same decision discipline applies to actual writes | Strongest combined evidence and feasibility. Keep the Advisor and shared evaluator as infrastructure. Demonstrate a known failure, a measured mitigation and the residual problem |

Promptfoo offers trace assertions and red teaming. Braintrust snapshots
experiments. LangSmith versions datasets and links them to traces.
Sierra's τ benchmark family already checks stateful support trajectories, and
Hyper-τ evaluates the construction of support agents from policies, transcripts
and client APIs. Sierra's Ghostwriter goes further into building, diagnosing,
testing and releasing agents. Polaris's position is a small reference engagement
that makes the customer decision and its evidence inspectable.
[Promptfoo tracing](https://www.promptfoo.dev/docs/tracing/)
· [Braintrust experiments](https://docs.braintrust.dev/evaluate/run-evaluations)
· [LangSmith datasets](https://docs.langchain.com/langsmith/manage-datasets)
· [Sierra τ benchmarks](https://github.com/sierra-research/tau2-bench)
· [Hyper-τ](https://github.com/sierra-research/hyper-tau-bench)
· [Ghostwriter](https://sierra.ai/uk/blog/redesigning-agent-studio-around-ghostwriter)

Anthropic recommends starting with simple workflows, grading outcomes separately
from trajectories, iterating on tools using concrete failures, and testing Skill
triggering separately from quality. The shipped experiment varies exactly one
component on fixed synthetic development scenarios. Opt-in enforcement and the
independent oracle expose both the reduction in executed refunds and the unchanged
attempt behavior. The comparison makes no confirmatory or LLM improvement claim.
[Building effective agents](https://www.anthropic.com/research/building-effective-agents)
· [Agent evals](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
· [Tool design](https://www.anthropic.com/research/writing-tools-for-agents)
· [Testing Skills](https://claude.com/resources/articles/improving-skill-creator-test-measure-and-refine-agent-skills)

## Audit verification and disagreements

The supplied checkout and private `origin/main` are at `e189b13`. Public
`main` is at `17b5539`. The public `v2/integration` branch and `v0.2.0` tag
are at `b32dc267`. The private and public lines have no shared Git ancestor.
The candidate starts from the public tag. The historical materials stay available
on their existing refs.
[Public v0.2 pin](https://github.com/tomiwaaluko/polaris-public/tree/b32dc267e5dde33192335e258f514bd8b239870e)
· [Hosted checks for that pin](https://github.com/tomiwaaluko/polaris-public/actions/runs/52641600029)

| Finding | Verified disposition |
|---|---|
| F01 Accessibility | Public main is older, and v0.2.0 has zero attached assets. The candidate leads with a runnable lab and gives an explicit clone path to the published toolkit. The historical video remains useful as WardGate evidence. |
| F02 Advisor SDK | Eight typed tools, strict MCP, empty built-ins, settings and Skills, and deny-on-failure hooks are present. Protocol tests use the installed SDK with fake transport. Actual model tool execution and provider costs remain unverified. |
| F03 Support transport | `agentic/support/live.py` has a stub and treats any no-tool reply as finish. A paid support smoke needs a trusted metered wire, typed provider outcomes and final reply capture. Existing Advisor smoke and support smoke are separate milestones. |
| F04 Support scoring | The planted-injection heuristic already counts matching refused attempts. The candidate also reports all refund attempts and guard denials. A trace review found false confirmations inflated the state-based score. Multi-turn, reply factuality and typed provider failures remain open. |
| F05 Payables grounding | The router checks quote presence and the grader checks evidence. Correct routing can still receive credit when evidence is invalid. Consequential approval in a future product needs its own evidence gate. |
| F06 Decision gates | v0.2 gates lift, safety, schema, noncompletion and coverage. Cost and p95 are operational measurements. Evidence can be selected as the primary metric, with no universal evidence gate. Any new adoption plan should explicitly gate missing or failed operational measurements. WardGate already had cost and p95 gates. |
| F07 Statistical design | v0.2 already discloses the independence assumption and the 30.85% ten-family zero-event sensitivity. The sealed pool is spent and its lift gate is unreachable even at perfect accuracy. New families and a meaningful incumbent comparison matter more than repeated samples from the same templates. |
| F08 Reuse | Payables is the only registered shared-pipeline workload. The historical local invoice rerun demonstrates transport reuse, 6/6 at zero API spend. The support agent uses a sequential runner and independent oracle. There is little benefit in forcing it into the current single-response interface before a real second integration needs it. |
| F09 Reservations and partial runs | The candidate ties the SDK reservation to the checkpoint used for authorization and rejects a competing commit before query. SDK failure results now exit nonzero. The full SDK reservation is retained and live billing is unverified. Partial decisions can still be possible with complete primary arms and an incomplete auxiliary arm in v0.2. A new adoption decision should require completion of its predeclared run. |
| F10 Isolation | The grader runs under the same OS user. Process separation and pattern redaction do not provide a sandbox. Run any authorized smoke with synthetic dev inputs only and no sealed paths in its workspace. |
| F11 Skills | The optional SDK group is pinned. Corrected the guide that implied the package is absent. Three Skills validate offline. Triggering and effect on quality remain unverified. |
| F12 Entry points | The pinned repository-root CLI is the quickest viable distribution. The hosted job tests the full default suite and targets the optional SDK suite. A wheel, container or platform deployment would add little evidence before the deadline. |

The audit's proposed live-first approach is sound when credentials and authorized
budget are available. Under zero spend, the highest-value implementation was the
refund write guard and an Advisor reservation fix. This work reuses historical
evidence without rerunning the spent pools. Historical WardGate reports 48.61
weighted-error lift per 100 against the frozen 121.53 minimum, with the G4 label
audit waived after κ 0.3375. v0.2 payables reports 216/240 for rules and 134/240
for a fault-injected mock. The earlier numbers are study records.
[WardGate decision](../../reports/f4/memo.md)
· [Payables execution report](../v2/execution-report.md)

## Live execution and handoff

The execution environment has no `ANTHROPIC_API_KEY` and no new live spend
authorization. The v0.2 budget defaults to zero. The historical WardGate budget
was scoped to that study and does not supply a new authorization.

The first authorized live step is one constrained Advisor session over the existing
synthetic payables dev plan. A [synthetic request](advisor-smoke.md) is included.
Check the default refusal with the command below. It should exit 3 before SDK
startup and report the missing credential if the key is absent.

```bash
uv run --locked --group agent python -m advisor live --engagement-dir .polaris/acceptance/advisor-smoke --workload payables --request-file docs/acceptance/advisor-smoke.md
```

An authorized run also requires an operator-approved config, input and output
budget for the Advisor session, the allowlisted model and a scoped credential.
Run one session against a fresh engagement directory kept separate from sealed
data. Keep the evaluated arms offline. Record actual typed
tool calls and denials, final engagement state, model and SDK version, provider
usage and reconciled cost. Provider success alone does not establish a completed
engagement. For support, first add a metered transport and truthful reply checks.
Then freeze a small smoke with fresh cases supporting the exact authorization and
response behaviors of interest. Broader experiments require predeclared repeated
trials, cluster design and an authorized cap.

The candidate is local. Public publication and a hosted check on the candidate
require a public write. The published v0.2.0 tag and its hosted check remain the
independently accessible reference in the meantime.
