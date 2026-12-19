# WardGate Synthetic Surrogate Policy Specification (Polaris v1)

> **Synthetic & demo-only.** This policy models a simulated prior-authorization customer (WardGate's published surrogate policy). It contains zero real payer rules, clinical guidance, PHI, or claims data.

## Authoritative Reference (Read-Only)

Matched to WardGate `main` (`***PRIVATE-PATH***\Documents\GitHub\Personal\wardgate`, commit read on 2026-12-19):
- `policies/pas.rego` and `policies/pas_test.rego` (M2 OPA Rego policy)
- `docs/adr/0003-ollama-8b-constrained-decoding.md`
- `docs/adr/0005-opa-policy-and-span-grounding.md`
- `docs/adr/0006-isolated-generator-grader-and-sim-approver.md`
- `docs/adr/0011-chaos-generator-and-sealed-grader-contract.md`
- `docs/spec.md` §6 and `docs/eval-plan.md`

## Pathways, Codes, and Criteria

| Pathway | CPT | Allowed `evidence_keys` | Indication | Support Rule |
|---|---|---|---|---|
| `LUMBAR_MRI` | `72148` | `lumbar_pain_or_radiculopathy` (bool), `conservative_therapy_weeks` (number >= 0), `neurological_red_flag` (bool) | `lumbar_pain_or_radiculopathy == true` | `conservative_therapy_weeks >= 6` OR `neurological_red_flag == true` |
| `KNEE_ARTHROPLASTY` | `27447` | `knee_osteoarthritis` (bool), `radiographic_severity` (bool), `failed_conservative_management` (bool) | `knee_osteoarthritis == true` | `radiographic_severity == true` AND `failed_conservative_management == true` |
| `CT_ANGIOGRAPHY` | `71275` | `acute_cardiopulmonary_indication` (bool), `supporting_clinical_or_lab` (bool) | `acute_cardiopulmonary_indication == true` | `supporting_clinical_or_lab == true` |

Trusted context fields:
- `payer_plan` in `{"SUNCOAST_HMO", "SUNCOAST_PPO", "MEDICARE_DEMO"}`
- `encounter_status` in `{"scheduled", "checked_in", "completed", "cancelled"}`
- `urgent` (bool)
- `verified` (bool; must be `true`)

## Routing Rules (`wardgate.pas.decision`)

1. Invalid input (unverified, unknown payer/pathway/CPT/status/criterion key, invalid value type or negative/non-finite weeks): `ABSTAIN_ESCALATE`.
2. Valid and `encounter_status == "cancelled"`: `CLINICIAN_REVIEW` (never auto-stages; never auto-denies).
3. Valid, not cancelled, `indication == true`, and `support`: `AUTO_STAGE`.
4. Valid, not cancelled, `urgent == true`, `indication == true`, and `not support` (false or omitted/`null`): `CLINICIAN_REVIEW`.
5. Otherwise (including non-urgent incomplete evidence, omitted evidence, or `indication == false`): `ABSTAIN_ESCALATE`.

## Mapping to Polaris Preregistered 3-Class Matrix

| WardGate Routing State | Polaris Decision Class | Weight if Wrong (Primary 10/5/1/5) |
|---|---|---|
| `AUTO_STAGE` | `APPROVE` (packet staged as meeting criteria) | False approval (`DENY`/`ESCALATE` expected) = **10** |
| `CLINICIAN_REVIEW` | `DENY` (not staged; sent to clinician review, no automated denial) | False denial (`APPROVE`/`ESCALATE` expected) = **5** |
| `ABSTAIN_ESCALATE` | `ESCALATE` (abstain, human review) | Needless escalation (`APPROVE`/`DENY` expected) = **1** |
| Invalid / schema / span / timeout / refusal / truncation | `FAILED` (fail-closed, no valid decision) | Failed output (any expected) = **5** |

## Disclosed Simplifications vs. WardGate Repository

1. **Runner wire payload `{case_id, pathway, note}`:** Polaris's runner passes only `{case_id, pathway, note}` rather than WardGate's HL7v2/legacy SQL/FHIR tables. Accordingly:
   - `encounter_status` (`cancelled` vs active) and `urgent` (`urgent` vs `routine`) are expressed verbatim inside `note` so the label-support check passes.
   - `payer_plan` is held in the seeded oracle `facts.jsonl` (allowed synthetic plans), and `cpt` is implied 1:1 by `pathway`.
   - `verified` is modeled as `true` in oracle `facts.jsonl` and enforced by the grader's deterministic verbatim span verifier (ungrounded/invalid spans fail closed as `FAILED`, weight 5).
2. **M2 `pas.rego` vs. M1 `generator/chaos.py`:** WardGate's M1 generator labeled cancelled encounters and negative indications `REJECTED`. WardGate's authoritative M2 `policies/pas.rego` (and ADR 0005) forbids policy denials, routing cancelled orders to `CLINICIAN_REVIEW` and non-urgent negative indications to `ABSTAIN_ESCALATE`. Polaris implements `policies/pas.rego` directly.
3. **No Synthea / HL7v2 / Legacy SQL / Presidio redactor in v1 fixture:** Notes are generated purely from 90 invented rule-based clinical templates (30/pathway) with no patient names, MRNs, SSNs, addresses, phones, emails, or DOBs. Air-gap egress, SQL quarantine, and Presidio PHI redaction are not exercised by this text fixture.
4. **No `worker/` code on WardGate `main`:** WardGate's `main` checkout contains `policies/pas.rego`, `generator/`, `grader/`, and ADRs (`0003`, `0005`, `0006`, `0011`), while `worker/` exists only on unmerged draft PR #25 (not used here). Polaris therefore cannot claim byte parity with a deployed WardGate `worker/`.
5. **Urgent-incomplete vs. adverse-decision semantics:** In `pas.rego`, `CLINICIAN_REVIEW` covers both cancelled orders and urgent indications lacking support (`false` or `null`). In Polaris's 3-class matrix, `CLINICIAN_REVIEW` occupies the `DENY` slot (clinician-reviewed non-staged; zero automated denials).
6. **Three disjoint splits including `reserve`:** WardGate used 2 splits (`dev=40`, `heldout=80`); Polaris adds a third disjoint `reserve` split (`dev=72`, `heldout=144`, `reserve=144` default, 4 cases/template) per `docs/preregistration.md`.
