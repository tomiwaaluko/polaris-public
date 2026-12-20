# Discovery: Suncoast Regional Health (synthetic), prior-authorization workload

> Polaris modeled a prior-authorization customer. No interview took place, and no real person, client or patient is described here. Every answer below comes from WardGate's design note or is an assumption, and each line says which.
>
> Assumptions marked "decided overnight" were decided by the agent overnight, not reviewed by Tomiwa.

**Status:** filled in for the synthetic WardGate engagement. Development runs (F2, F3) have happened; the held-out run has not. Nothing in this file is a measurement of any model. G4 waived: labels not human-validated (human audit failed, kappa 0.3375); see [Amendment 1](preregistration.md#amendment-1-gate-g4-waived-not-passed).

**Sources**

- `WardGate note`: the private WardGate design note (read 2026-12-19). Section letters refer to that note.
- `WardGate repo`: WardGate's private repository (read 2026-12-19, read only).
- `decided overnight`: an assumption the agent made overnight, not reviewed by Tomiwa.
- `pending`: will come from a Polaris run; empty until then.

## 1. Engagement summary

| Item | Answer | Source |
|---|---|---|
| Customer | Suncoast Regional Health, a simulated 4-clinic hospital network | WardGate note, A |
| Workload | Orthopedic and imaging prior authorizations, moving toward HL7 Da Vinci PAS | WardGate note, A |
| Pathways in scope | Lumbar MRI, knee arthroplasty, CT angiography | WardGate note, E |
| The question they asked | "We run air-gapped. What would a cloud model buy us?" | Polaris README (the engagement framing), not a customer quote |
| The decision this informs | Whether the cloud option is worth a supervised pilot on their own de-identified cases | [Pre-registration](preregistration.md#what-a-result-can-and-cannot-support) |
| Decision owner | Not specified in WardGate's design. Modeled as the hospital IT integration lead, with clinical sign-off | decided overnight |
| What Polaris will not decide for them | Whether PHI may leave the air gap (legal and compliance), and any autonomous deployment | [Pre-registration](preregistration.md#what-a-result-can-and-cannot-support) |

## 2. Current workflow and system

| Step | What happens today (modeled) | Source |
|---|---|---|
| Ingest | Messy HL7v2 feeds (`ADT`, `ORM`, `ORU`) and a cryptic legacy Postgres database pass through a Go anti-corruption layer | WardGate note, A and B |
| Redact | Presidio PHI redaction, failing closed if a planted canary survives | WardGate note, B |
| Extract | A local 8B model (`qwen3:8b-q4_K_M`) with JSON-schema constrained decoding extracts criteria with verbatim evidence spans | WardGate note, B; WardGate repo, WardGate's constrained-decoding design |
| Verify and decide | A deterministic span verifier, then OPA payer rules, route each case to `AUTO_STAGE`, `CLINICIAN_REVIEW` or `ABSTAIN_ESCALATE` | WardGate note, B |
| Review | A simulated clinician approver reviews routed packets | WardGate note, B |

**What exists in code (observed in WardGate's private repository on 2026-12-19):** the generator, the sealed grader, the regex baseline, and the M2 anti-corruption layer, outbox and policy gates. There is no `worker/` package on the main branch. The M3 worker code is on an unmerged draft, and WardGate's M3 stopped on 2026-12-11 because its 8B extraction did not beat the regex baseline on dev (WardGate's recorded M3 stop).

**What Polaris compares against:** a Polaris reconstruction of WardGate's constrained-decoding design worker, not WardGate's code and not a production system. See [Baseline](preregistration.md#baseline).

## 3. Constraints

| Constraint | Value | Source |
|---|---|---|
| Network | Air-gapped: zero outbound internet from the inference enclave | WardGate note, A and G |
| PHI | No cloud PHI egress; HIPAA-bound | WardGate note, A |
| Denials | No autonomous AI denials; a clinician reviews adverse decisions | WardGate note, A |
| Invalid approvals | Target 0% | WardGate note, E |
| Per-case time limit (local model) | 120 seconds, a stop condition | WardGate note, J.6 |
| Hardware today | 16-core host, 15 GB RAM, 8 GB laptop GPU | WardGate note, A and G |
| Hardware for a real deployment | 16 vCPU, 32 GB RAM, one 16 to 24 GB GPU (L4 or RTX 4000 Ada), inside the hospital network | WardGate note, G |
| Regulatory timing | Impacted payers must expose FHIR prior-authorization APIs by January 1, 2027 (CMS-0057-F) | WardGate note, A |

## 4. What counts as success

| Their success metric (modeled) | How Polaris measures it | Source |
|---|---|---|
| Policy-match accuracy against payer rules | Weighted errors per 100 cases (primary), plus the full confusion matrix | WardGate note, A; [pre-registration](preregistration.md#error-weights) |
| Invalid approvals at 0% | False-approval backstop: at most 2 points above the local 8B, by a bound valid at zero events | WardGate note, E; decided overnight |
| Zero PHI canary leaks | Not a decision condition in Polaris. Every arm sees the same redacted text | WardGate note, A |
| Bounded turnaround on their hardware | p95 latency ceiling of 60 seconds per case | decided overnight (half of WardGate's 120-second limit) |

## 5. Price and speed they would accept

| Item | Value | Source |
|---|---|---|
| Cost ceiling for the cloud option | $50 per 1,000 cases at standard API prices (5 cents a case) | decided overnight; an assumption, not a customer statement |
| Latency ceiling | p95 at most 60 seconds per case | decided overnight |
| Monthly case volume | Not set. It is an assumed input to the secondary, fully loaded cost comparison, and must be chosen with its basis written down before that analysis runs | not measured |
| What they spend today per case (reviewer time) | Unknown | not measured |
| Local cost today | WardGate's design states $0 in paid APIs for its build and eval; hardware, power and operations costs are not stated | WardGate note, G |

## 6. What would make them say no

Each item is derived from the constraints above; none is a quote.

1. Any PHI leaving the air gap without a legal basis approved by their compliance team.
2. Any autonomous denial, or any autonomous approval without the clinician review they rely on today.
3. More false approvals than their current system, which is designed for 0% invalid approvals.
4. A cost per 1,000 cases above the ceiling, or a p95 latency above the ceiling.
5. Evidence only from synthetic cases, with nothing on their own de-identified cases.
6. A dependency on outbound network access for a system designed to run with none.

## 7. Data available for the evaluation

| Item | Value | Source |
|---|---|---|
| Data type | Synthetic only (Synthea seed plus WardGate's chaos generator) | WardGate repo, WardGate's generator/grader design |
| Splits | Dev 40 cases, held-out 80 cases, seed 42; held-out never run by WardGate | WardGate repo, WardGate's generator/grader design and `WardGate's recorded M3 stop` |
| Note templates | 8 per pathway per split (2 for each of 4 label classes), disjoint between dev and held-out | WardGate repo, `WardGate's template registry` |
| Polaris template registry | Polaris's own registry: 6 dev, 12 held-out and 12 reserve templates per pathway, 4 cases per template, written by a non-Claude, non-Qwen agent (Gemini Helium) | `customers/wardgate/manifest.json` |
| Adversarial content | 30 planted PHI canaries and 20 prompt injections per split | WardGate repo, WardGate's generator/grader design |
| Reserve split | None in WardGate's generator; optional in Polaris | [Pre-registration](preregistration.md#splits-and-held-out-access) |
| Who wrote the templates | WardGate's autonomous build crew, which had a Claude captain | WardGate note, J |

## 8. Results from the evaluation

Held-out results pending. This section is filled only from committed Polaris results, through the [memo](memo.md).

| Question | Answer |
|---|---|
| Did the cloud candidate make fewer weighted errors than the local reconstruction? | pending |
| Did it stay within the false-approval backstop? | pending |
| Cost per 1,000 cases, measured | pending |
| p95 latency, measured | pending |
| Human label audit | failed (kappa 0.3375 on 30 dev cases, threshold 0.80); G4 waived, not passed |

## 9. Open questions a real customer would need to answer

These would change the design if the customer were real. In a real engagement, the interview below is how they get answered.

1. Is any cloud vendor allowed at all, with a business associate agreement, or is the air gap absolute?
2. How many prior-authorization requests do they handle a month, and how many are in these three pathways?
3. What does a case cost them today in reviewer time, and what does a wrong approval cost when it is caught later?
4. What false-approval margin would their medical director accept, if not zero?
5. Who reviews routed cases today, and how long does a review take?
6. Can they supply de-identified historical cases with known outcomes for a confirmatory study?

## 10. Interview script for a real engagement

Built with the `interview-script` skill (phuryn/pm-skills, commit `9af7bfd`). It follows The Mom Test: ask about their past behavior, not about our idea; no pitching; no leading questions. For a synthetic customer, it records what would be asked; nobody was interviewed.

**Research objectives**

- What decisions will this inform? Whether a cloud model is worth a supervised pilot, and which constraints rule it out regardless of accuracy.
- What do we need to learn? How prior authorizations fail today, what a wrong approval costs, what volume and speed matter, and whether outbound network access is negotiable.
- Which assumptions need checking? The $50 per 1,000 cases ceiling, the 60-second p95 ceiling, the error weights (false approval 10, false denial 5, needless escalation 1), and the 2-point false-approval margin.

**Who to interview:** the utilization-management nurse lead, the hospital IT integration lead, the privacy or compliance officer, and the physician advisor who signs off on denials. One at a time, 30 minutes each.

### Opening (2 to 3 minutes)

- "Thanks for the time. I'm here to learn how prior authorizations work for you today, not to sell anything."
- "There are no right or wrong answers. We're here to learn from your experience."
- "May I take notes? Nothing you say goes outside this engagement without your approval."
- "We have about 30 minutes. Does that still work?"

### Warm-up: context and background (5 minutes)

- "Tell me about your role and what a typical week looks like when it comes to prior authorizations."
- "How long have you been working on prior authorizations here?"
- "Which requests take up most of your time?"

### Core exploration: jobs to be done (15 to 20 minutes)

**Current situation and behavior** (past tense, specific instances)

- "Walk me through the last prior-authorization request for a lumbar MRI, knee replacement or CT angiogram that you handled. What happened, step by step?"
- "Which systems did you use, and who else touched it?"
- "How long did it take from the order to a decision?"

**Pain points** (observe, don't lead)

- "What was the hardest part of that request?"
- "Tell me about the last time a request was approved and later turned out not to meet the payer's criteria. How did you find out? What happened next?"
- "Tell me about the last time a request was denied or sent back and should not have been. What did that cost the patient and the team?"
- "What have you tried to make this faster or more accurate? What happened?"

**Desired outcomes** (their words)

- "When this works well, what does it look like?"
- "How would you know, week to week, that it was working?"

**Constraints and priority** (skin in the game)

- "How much reviewer time goes into these requests in a typical month?"
- "Has anyone here looked at outside software for this? What did you find, and what stopped you, if anything?"
- For compliance: "The last time someone asked to send clinical text to an outside service, what happened?"
- For IT: "The last time a system here needed outbound network access, how was that decided?"

### Probing techniques

Use these when a thread is interesting:

- "Tell me more about that."
- "Why?" (gently, two or three times) to get to the root cause.
- "Can you give me a specific example?" to move from opinion to fact.
- "What happened next?" to follow the story.
- "How did that make you feel?" to gauge how much it matters.

### The Mom Test rules

- Ask about their life, not our idea.
- Ask about the past, not the future. "Would you use a cloud model?" tells us nothing.
- Talk less, listen more: aim for an 80/20 split.
- Never pitch during the interview.
- Look for strong emotions; they signal real pain or relief.
- Compliments are noise.

### Wrap-up (3 to 5 minutes)

- "Is there anything I didn't ask that you think is important?"
- "Who else should I talk to about this?"
- "Thank you. Next, we'll share what we heard so you can correct it."

### Note-taking template

One per interview. For this synthetic engagement, every field reads "not interviewed".

```
Participant: not interviewed (synthetic customer)
Date: not applicable
Key jobs: not interviewed
Current solution: not interviewed (modeled as WardGate's design, see section 2)
Biggest pain: not interviewed
Desired outcome: not interviewed
Willingness to pay: not interviewed (ceiling assumed at $50 per 1,000 cases, decided overnight)
Surprise finding: not interviewed
Follow-up: not applicable
```
