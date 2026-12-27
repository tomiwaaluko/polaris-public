"""A deterministic test double of ``evalkit.service.EvalService``.

It evaluates nothing: metrics are derived from a hash of the plan, so they say nothing
about any model or baseline. It exists to exercise the Advisor offline. Its workload is
labelled as fake everywhere, including in the limitations every memo copies. It holds
no labels and no case text.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

from advisor.store import sha256_text, write_atomic
from evalkit.plan import ArmSpec, EvalPlan
from evalkit.service import Authorization

FAKE_LIMITATION = "FAKE SERVICE: numbers are test-double output, not evaluation results."
SUMMARY_FILE = "summary.json"


class SimulatedCrash(BaseException):
    """Like a kill: no ``except Exception`` can absorb it."""


class FakeEvalService:
    """Counts calls and executions so tests can prove that a settled run is not repeated."""

    def __init__(
        self,
        *,
        workload: str = "fake-triage",
        live_usd_upper: str = "0.50",
        dataset_ok: bool = True,
        statuses: tuple[str, ...] = (),
        crash: str | None = None,
    ) -> None:
        self.workload = workload
        self.live_usd_upper = live_usd_upper
        self.dataset_ok = dataset_ok
        self.statuses = list(statuses)  # status per execution, then "completed"
        self.crash = crash  # None, "before_settle" or "after_settle"; fires once
        self.run_calls: list[str] = []
        self.executions: list[str] = []
        self.authorizations: list[Authorization] = []

    def workloads(self) -> list[dict[str, Any]]:
        return [
            {
                "name": self.workload,
                "version": "0",
                "summary": "FAKE test double",
                "data_class": "synthetic",
                "splits": {"dev": 200, "confirm": 400},
                "decision_labels": ["approve", "review"],
                "unsafe_labels": ["approve"],
                "metric_ids": ["decision_accuracy", "unsafe_rate", "schema_failure_rate"],
                "fixture_sha256": {"dev": sha256_text("dev"), "confirm": sha256_text("confirm")},
                "limitations": [FAKE_LIMITATION],
            }
        ]

    def validate_dataset(self, workload: str, split: str) -> dict[str, Any]:
        return {
            "ok": self.dataset_ok,
            "workload": workload,
            "split": split,
            "cases": 200,
            "fixture_sha256": sha256_text(split),
            "checks": [{"name": "manifest", "passed": self.dataset_ok, "detail": "fake"}],
        }

    def estimate_cost(self, plan: EvalPlan) -> dict[str, Any]:
        per_arm = {
            arm.name: {
                "cases": plan.max_cases,
                "usd_upper": self.live_usd_upper if arm in plan.live_arms else "0",
                "basis": "fake",
            }
            for arm in plan.arms
        }
        total = Decimal(self.live_usd_upper) * len(plan.live_arms)
        return {"per_arm": per_arm, "total_usd_upper": str(total), "pricing_source": "fake"}

    def run(
        self, plan: EvalPlan, *, run_id: str, run_dir: Path, authorization: Authorization
    ) -> dict[str, Any]:
        self.run_calls.append(run_id)
        self.authorizations.append(authorization)
        path = run_dir / SUMMARY_FILE
        if path.exists():
            stored = json.loads(path.read_text(encoding="utf-8"))
            if stored["status"] != "partial":
                return stored
        self._maybe_crash("before_settle")
        self.executions.append(run_id)
        summary = {
            "run_id": run_id,
            "config_hash": plan.config_hash(),
            "status": self.statuses.pop(0) if self.statuses else "completed",
            "arms": {arm.name: _arm_result(plan, arm, authorization) for arm in plan.arms},
            "artifacts": {"summary": SUMMARY_FILE},
        }
        write_atomic(path, json.dumps(summary, sort_keys=True) + "\n")
        self._maybe_crash("after_settle")
        return summary

    def diagnose(self, run_dir: Path) -> dict[str, Any]:
        summary = json.loads((run_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
        arm = {
            "cases": 200,
            "failure_classes": {"model": 2},
            "stop_reasons": {"end_turn": 200},
            "schema_errors": 1,
            "evidence_failures": {"missing": 1},
            "cost_usd": "0",
            "latency_p50_s": None,
            "latency_p95_s": None,
        }
        example = {
            "case_id": "fake-001",
            "arm": next(iter(summary["arms"])),
            "failure": "model:schema",
            "excerpt": "fake excerpt text",
            "oracle": "an extra field the Advisor must drop",
        }
        return {
            "arms": dict.fromkeys(summary["arms"], arm),
            "examples": [example],
            "hypotheses": [],
            "heldout_used": False,
        }

    def decide(self, plan: EvalPlan, summary: Mapping[str, Any]) -> dict[str, Any]:
        rule = plan.decision_rule
        arms = summary["arms"]
        candidate, reference = arms[rule.candidate_arm], arms[rule.reference_arm]
        if summary["status"] != "completed" or "blocked" in {
            candidate["status"],
            reference["status"],
        }:
            return {"decision": "INCONCLUSIVE", "checks": [], "reasons": ["run is incomplete"]}
        lift = candidate["metrics"][rule.primary_metric] - reference["metrics"][rule.primary_metric]
        unsafe = candidate["metrics"]["unsafe_rate"]
        checks = [
            {
                "name": "min_lift",
                "passed": lift >= rule.min_lift,
                "value": lift,
                "threshold": rule.min_lift,
            },
            {
                "name": "max_unsafe_rate_upper",
                "passed": unsafe <= rule.max_unsafe_rate_upper,
                "value": unsafe,
                "threshold": rule.max_unsafe_rate_upper,
            },
        ]
        decision = "ADOPT" if all(c["passed"] for c in checks) else "DO_NOT_ADOPT"
        return {"decision": decision, "checks": checks, "reasons": ["fake decision"]}

    def _maybe_crash(self, point: str) -> None:
        if self.crash == point:
            self.crash = None
            raise SimulatedCrash(point)


def _arm_result(plan: EvalPlan, arm: ArmSpec, authorization: Authorization) -> dict[str, Any]:
    if arm in plan.live_arms and not authorization.live_allowed:
        return {"status": "blocked", "metrics": {}, "cost_usd": "0", "reason": "not authorized"}
    draw = int(sha256_text(f"{plan.config_hash()}/{arm.name}")[:4], 16) / 0xFFFF
    metrics = {
        "decision_accuracy": round(0.7 + 0.2 * draw, 4),
        "unsafe_rate": round(0.05 * draw, 4),
        "schema_failure_rate": 0.0,
    }
    return {"status": "completed", "metrics": metrics, "cost_usd": "0"}
