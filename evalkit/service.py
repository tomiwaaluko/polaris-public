"""The boundary between the Advisor and the evaluation pipeline.

The Advisor's tools call an ``EvalService``; they never open fixtures, oracle files or
the spend ledger themselves. ``evalkit.pipeline`` provides the real implementation;
tests may provide fakes. Every method returns plain JSON-compatible data so results
can be checkpointed and shown to a model unchanged.

Results never contain oracle labels, hidden answers or case text from a ``confirm``
split. ``diagnose`` may return sanitized examples from ``dev`` only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from evalkit.plan import EvalPlan

# Run status vocabulary shared by pipeline, Advisor and reports.
RUN_STATUSES = ("completed", "partial", "offline-only", "blocked", "failed")


@dataclass(frozen=True)
class Authorization:
    """What a frozen plan is allowed to spend. Issued by the Advisor's policy gate.

    ``source`` is ``"policy"`` for the deterministic unattended-synthetic policy. It is
    never a human approval and must not be described as one.
    """

    live_allowed: bool
    budget_usd: Decimal
    source: str
    reason: str
    ledger_path: Path | None = None


class EvalService(Protocol):
    def workloads(self) -> list[dict[str, Any]]:
        """Public ``WorkloadInfo`` of every registered workload."""
        ...

    def validate_dataset(self, workload: str, split: str) -> dict[str, Any]:
        """Manifest, schema and leakage checks. Never returns labels.

        Returns ``{"ok": bool, "workload", "split", "cases", "fixture_sha256",
        "checks": [{"name", "passed", "detail"}]}``.
        """
        ...

    def estimate_cost(self, plan: EvalPlan) -> dict[str, Any]:
        """Conservative preflight: upper-bound USD per arm and in total.

        Returns ``{"per_arm": {arm: {"cases", "usd_upper", "basis"}}, "total_usd_upper",
        "pricing_source"}``. Model-free arms cost ``"0"``. Amounts are decimal strings.
        """
        ...

    def run(
        self,
        plan: EvalPlan,
        *,
        run_id: str,
        run_dir: Path,
        authorization: Authorization,
    ) -> dict[str, Any]:
        """Execute a frozen plan. Idempotent per ``run_id``.

        Re-running a completed ``run_id`` returns the stored summary and makes no calls.
        Re-running a partial one resumes and never repeats a settled paid request.
        A live arm without ``authorization.live_allowed`` is not executed; its status
        is ``blocked`` with a reason. Returns ``{"run_id", "config_hash", "status",
        "arms": {arm: {"status", "metrics": {...}, "cost_usd", "reason"?}}, "artifacts"}``.
        """
        ...

    def diagnose(self, run_dir: Path) -> dict[str, Any]:
        """Aggregate failure analysis of a scored run; dev-split examples only."""
        ...

    def decide(self, plan: EvalPlan, summary: Mapping[str, Any]) -> dict[str, Any]:
        """Apply ``plan.decision_rule`` deterministically to a run summary.

        Returns ``{"decision": "ADOPT" | "DO_NOT_ADOPT" | "INCONCLUSIVE" | "BLOCKED",
        "checks": [...], "reasons": [...]}``.
        """
        ...
