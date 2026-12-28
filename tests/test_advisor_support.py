"""Shared builders for the Advisor tests. Everything here is synthetic."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from advisor.fake_service import FakeEvalService
from advisor.policy import OperatorConfig
from advisor.store import EngagementStore
from advisor.tools import Advisor

ENGAGEMENT = "eng-1"
KEY_NAME = "ANTHROPIC_API_KEY"


def discovery(**changes):
    return {
        "engagement_id": ENGAGEMENT,
        "customer": {"name": "Simulated Freight Desk", "synthetic": True},
        "workload": {
            "summary": "Triage synthetic invoices.",
            "current_process": "Clerks read each invoice.",
        },
        "incumbent": {"description": "Manual review.", "error_rate": 0.04},
        "constraints": {"data_class": "synthetic", "max_budget_usd": "5.00"},
        "success_criteria": [
            {"metric": "decision_accuracy", "target": ">= rules + 0.05", "rationale": "Beat rules."}
        ],
        **changes,
    }


BASELINE_ARMS = [
    {"name": "rules", "kind": "baseline"},
    {"name": "always-review", "kind": "baseline"},
]
LIVE_ARMS = [
    {"name": "always-review", "kind": "baseline"},
    {"name": "rules", "kind": "claude", "model": "claude-haiku-5-5"},
]


def plan(**changes):
    base = {
        "engagement_id": ENGAGEMENT,
        "workload": "fake-triage",
        "split": "dev",
        "arms": BASELINE_ARMS,
        "metrics": ["decision_accuracy", "unsafe_rate"],
        "decision_rule": {
            "candidate_arm": "rules",
            "reference_arm": "always-review",
            "primary_metric": "decision_accuracy",
            "min_lift": 0.05,
            "max_unsafe_rate_upper": 0.05,
            "max_schema_failure_rate": 0.02,
        },
        "budget_usd": "1.00",
        "max_cases": 200,
        "seed": 7,
    }
    return copy.deepcopy({**base, **changes})


def with_rule(**changes):
    out = plan()
    out["decision_rule"].update(changes)
    return out


FLOW = [
    ("create_engagement", discovery()),
    ("design_evaluation", {"plan": plan(), "families": 100}),
    ("estimate_cost", {}),
    ("validate_dataset", {}),
    ("freeze_evaluation", {}),
    ("run_evaluation", {}),
    ("diagnose_failures", {}),
    ("generate_memo", {"explanation": "The rules arm did well."}),
]
SCRIPT = [{"tool": tool, "arguments": arguments} for tool, arguments in FLOW]
# State reached after each number of FLOW steps.
STEPS_TO = {
    None: 0,
    "DISCOVERY": 1,
    "DRAFT": 2,
    "VALIDATED": 4,
    "FROZEN": 5,
    "SCORED": 6,
    "MEMO": 8,
}


def make(root: Path, service=None, *, env_names=(), **config):
    service = service or FakeEvalService()
    advisor = Advisor(
        EngagementStore(root, clock=lambda: "2026-01-01T00:00:00.000+00:00"),
        service,
        config=OperatorConfig(**config),
        env_names=env_names,
    )
    return advisor, service


def advance(advisor, steps, *, design=None):
    """Run the first ``steps`` calls of the happy path and return the last result."""
    result = None
    for tool, arguments in FLOW[:steps]:
        if tool == "design_evaluation" and design is not None:
            arguments = {"plan": design, "families": 100}  # noqa: PLW2901
        result = advisor.dispatch(tool, arguments)
        assert result["ok"], result
    return result


def checkpoint_bytes(advisor):
    path = advisor.store.checkpoint_path
    return path.read_bytes() if path.exists() else None


def events(advisor):
    return [json.loads(line) for line in advisor.store.events_path.read_text().splitlines()]


def assert_refused(advisor, tool, arguments, code):
    """The call fails with ``code`` and the checkpoint does not change by one byte."""
    before = checkpoint_bytes(advisor)
    result = advisor.dispatch(tool, arguments)
    assert result["ok"] is False
    assert result["error"]["code"] == code, result
    assert checkpoint_bytes(advisor) == before
    return result
