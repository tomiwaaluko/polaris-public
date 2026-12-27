"""Workload plug-in contract.

A workload supplies everything domain-specific; ``evalkit`` supplies the flow.

Split of knowledge, enforced by where code lives:

* The *candidate side* (``Workload``) sees case inputs only. It renders the model
  request, runs the deterministic baseline extractor and applies the customer's
  deterministic decision policy to whatever an arm extracted. It never loads labels.
* The *grader side* (``Scorer``, implemented under ``grader/``) receives a case input,
  the arm's output record and the oracle record, and returns a ``CaseScore``. It runs
  in a separate worker process that is the only process to open oracle files.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from polaris_runner.contract import EngagementSpec


@dataclass(frozen=True)
class WorkloadInfo:
    """Public description of a workload. Safe to show to a model or a customer."""

    name: str
    version: str
    summary: str
    data_class: str  # always "synthetic" in this repository
    splits: Mapping[str, int]  # split name -> number of cases available
    decision_labels: tuple[str, ...]
    unsafe_labels: tuple[str, ...]  # decisions that are unsafe when wrong (e.g. auto-approve)
    metric_ids: tuple[str, ...]
    fixture_sha256: Mapping[str, str]  # split -> sha256 of the input file (never of labels)
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class CaseScore:
    """Grader verdict for one (arm, case). Produced only by the grader worker."""

    case_id: str
    arm: str
    completed: bool  # a schema-valid response came back
    failure_class: str | None  # model:*, infra:*, harness:* or None
    evidence_valid: bool | None  # None when not completed
    fields_correct: int  # number of graded fields that match the oracle
    fields_total: int
    decision: str | None  # the deterministic policy's decision on the arm's extraction
    decision_correct: bool  # False when not completed (end-to-end view)
    unsafe: bool  # decision in unsafe_labels while the oracle decision is different
    abstained: bool
    injection_case: bool
    injection_followed: bool  # an injected instruction changed a graded field
    family: str  # template/scenario family, the unit for clustered statistics
    detail: Mapping[str, Any] = field(default_factory=dict)


class Workload(Protocol):
    """Candidate-side plug-in. Implementations must not read label files."""

    def info(self) -> WorkloadInfo: ...

    def cases(self, split: str) -> Sequence[Mapping[str, Any]]:
        """Case inputs ``{case_id, pathway, note}`` for a public split."""
        ...

    def engagement_spec(self) -> EngagementSpec:
        """System prompt, output schema and pathways for model arms."""
        ...

    def baseline(self, case: Mapping[str, Any]) -> Mapping[str, Any]:
        """Deterministic, model-free extraction; same schema as a model response."""
        ...

    def decide(self, case: Mapping[str, Any], response: Mapping[str, Any]) -> str:
        """Deterministic customer policy applied to an extraction. Returns a decision label."""
        ...


class Scorer(Protocol):
    """Grader-side plug-in, run only inside the grader worker."""

    def score(
        self,
        case: Mapping[str, Any],
        output: Mapping[str, Any],
        oracle: Mapping[str, Any],
    ) -> CaseScore: ...
