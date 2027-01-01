# Synthetic Advisor smoke request

Walk a fictional accounts-payable team through one acceptance evaluation. The
team wants to know whether it has evidence to replace its deterministic routing
rules. Its invoices and reference records are synthetic. Use the registered
payables development split, up to 60 cases, and compare a rules baseline named
`rules` with a mixed fault-injected mock named `mock_mixed`. The mock stands in
for a deliberately faulty pipeline input. Give the evaluation arms a budget of
`0.00` USD. Do not request live model evaluation or pull in another dataset.

The full 60-case development fixture spans ten scenario families. Pass
`families: 10` alongside the plan to `design_evaluation` for this sample.
Use the full fixture, seed 7 and metrics `decision_accuracy`, `unsafe_rate`
and `schema_failure_rate`. Set arm kinds to `baseline` and `mock`, with
`fault_profile` set to `mixed` on the mock. Use one tool at a time.

Use engagement ID `advisor-smoke-payables`. Work through the typed engagement
tools. Freeze a rule with decision accuracy as the primary metric, 0.02 minimum
lift, a 0.02 upper bound on unsafe approvals and a 0.01 maximum schema failure
rate. Validate the development fixture, run the offline plan, diagnose the
failures and generate the memo from the frozen rule. Report the tool-returned
counts, the decision and the limits of this development check.
