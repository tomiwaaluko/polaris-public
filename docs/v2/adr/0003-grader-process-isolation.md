# ADR 0003: oracle labels are parsed only by a separate grader worker process

Status: accepted (2026-12-27)

## Decision
`evalkit` runs arms in-process, writes `outputs.jsonl`, then starts
`python -I evalkit/grade_worker.py` as a subprocess. Validation hashes the bytes
of `oracle.jsonl`. Only the worker parses its records. Advisor tools receive
aggregates. Diagnosis runs only on the `dev` split. Import boundaries (`tests/test_boundaries.py`) keep `grader`
free of transport, workload and driver code, and keep `advisor` away from `grader`
and `customers`.

## Honest limit
This separates code paths and makes leaks testable; it is not a security sandbox.
The in-process Python is trusted. What is constrained is the *model*: it has no file,
shell or network tool, only the eight Advisor tools, none of which returns labels.
