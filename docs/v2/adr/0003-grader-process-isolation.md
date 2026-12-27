# ADR 0003: oracle files are opened only by a separate grader worker process

Status: accepted (2026-12-27)

## Decision
`evalkit` runs arms in-process, writes `outputs.jsonl`, then starts
`python -I -m evalkit.grade_worker` as a subprocess. Only that process opens
`oracle.jsonl`. Advisor tools receive aggregates; `diagnose` returns examples only
from the `dev` split. Import boundaries (`tests/test_boundaries.py`) keep `grader`
free of transport, workload and driver code, and keep `advisor` away from `grader`
and `customers`.

## Honest limit
This separates code paths and makes leaks testable; it is not a security sandbox.
The in-process Python is trusted. What is constrained is the *model*: it has no file,
shell or network tool, only the eight Advisor tools, none of which returns labels.
